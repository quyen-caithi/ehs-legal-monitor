// worker/index.js - Cloudflare Worker giữ ANTHROPIC_API_KEY làm proxy chat.
// Frontend chỉ gửi: câu hỏi, lang ("vi"|"ko"|"en", giá trị khác -> dùng "vi"), lịch sử ngắn.
// API key CHỈ lưu trong biến môi trường Worker (wrangler secret put ANTHROPIC_API_KEY).

const VALID_LANGS = { vi: "Tiếng Việt", ko: "한국어", en: "English" };
const NOT_IN_DATA = {
  vi: "Chưa có trong dữ liệu",
  ko: "데이터에 없습니다",
  en: "Not in the data"
};

const MAX_QUESTION = 1000;      // độ dài tối đa câu hỏi (ký tự)
const MAX_HISTORY = 8;          // số tin nhắn lịch sử tối đa
const MAX_HISTORY_MSG_LEN = 2000;
const MAX_ITEMS_PER_FILE = 30;  // số dòng dữ liệu mỗi file gửi làm ngữ cảnh (giảm chi phí token)
const RATE_LIMIT = 10;          // số request / phút / IP
const RATE_WINDOW_MS = 60000;

// Rate limit đơn giản trong bộ nhớ (per-isolate - đủ dùng cho mức miễn phí)
const rateMap = new Map();

// Origin được phép gọi API (đặt bằng biến ALLOWED_ORIGIN trong wrangler.toml / dashboard).
// Khác rỗng -> CHỈ origin này được set Access-Control-Allow-Origin, còn lại bị trình duyệt chặn.
let ALLOWED_ORIGIN_CFG = "";

function cors(request, response) {
  const origin = request.headers.get("Origin") || "";
  if (ALLOWED_ORIGIN_CFG && origin === ALLOWED_ORIGIN_CFG) {
    response.headers.set("Access-Control-Allow-Origin", origin);
    response.headers.set("Vary", "Origin");
  }
  response.headers.set("Access-Control-Allow-Methods", "POST, OPTIONS");
  response.headers.set("Access-Control-Allow-Headers", "Content-Type");
  return response;
}

function json(request, status, obj) {
  return cors(request, new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json" }
  }));
}

function checkRate(ip) {
  const now = Date.now();
  const arr = (rateMap.get(ip) || []).filter((t) => now - t < RATE_WINDOW_MS);
  if (arr.length >= RATE_LIMIT) {
    rateMap.set(ip, arr);
    return false;
  }
  arr.push(now);
  rateMap.set(ip, arr);
  return true;
}

function buildSystemPrompt(lang) {
  return [
    "Bạn là trợ lý EHS của hệ thống EHS Legal & Incident Monitor.",
    "CHỈ trả lời dựa trên dữ liệu JSON được cung cấp trong ngữ cảnh (văn bản pháp luật, xu hướng EHS, tai nạn lao động, sự cố môi trường & cháy nổ).",
    "Luôn dẫn nguồn khi trả lời: tên văn bản/tiêu đề + link_goc.",
    `Nếu không có dữ liệu liên quan, trả lời đúng câu: "${NOT_IN_DATA[lang]}". Tuyệt đối không bịa.`,
    "Không tự suy đoán ngày hiệu lực, con số, mức phạt - chỉ dùng số liệu có trong dữ liệu.",
    `Trả lời bằng ngôn ngữ ${VALID_LANGS[lang]} (${lang}), kể cả khi người dùng gõ bằng ngôn ngữ khác.`,
    "Trả lời ngắn gọn, dùng gạch đầu dòng khi liệt kê."
  ].join("\n");
}

function compactContext(files) {
  return {
    legal: (files.legal && files.legal.muc || []).slice(0, MAX_ITEMS_PER_FILE),
    trends: (files.trends && files.trends.muc || []).slice(0, MAX_ITEMS_PER_FILE),
    accidents: (files.accidents && files.accidents.muc || []).slice(0, MAX_ITEMS_PER_FILE),
    incidents: (files.incidents && files.incidents.muc || []).slice(0, MAX_ITEMS_PER_FILE)
  };
}

async function loadContext(env) {
  const base = (env.DATA_URL || "").replace(/\/+$/, "");
  if (!base) return null;
  const names = ["legal", "trends", "accidents", "incidents"];
  const results = await Promise.all(names.map(async (n) => {
    try {
      const r = await fetch(`${base}/${n}.json`, { signal: AbortSignal.timeout(15000) });
      return r.ok ? await r.json() : null;
    } catch (e) { return null; }
  }));
  const files = {};
  names.forEach((n, i) => { files[n] = results[i]; });
  return files;
}

async function handleChat(request, env) {
  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  if (!checkRate(ip)) {
    return json(request, 429, { error: "RATE_LIMITED" });
  }

  let body;
  try {
    body = await request.json();
  } catch (e) {
    return json(request, 400, { error: "INVALID_JSON" });
  }

  // lang: chỉ chấp nhận vi/ko/en, giá trị khác dùng "vi"
  const lang = VALID_LANGS[body.lang] ? body.lang : "vi";

  const question = typeof body.question === "string" ? body.question.trim() : "";
  if (!question) return json(request, 400, { error: "EMPTY_QUESTION" });
  if (question.length > MAX_QUESTION) return json(request, 400, { error: "QUESTION_TOO_LONG" });

  let history = Array.isArray(body.history) ? body.history : [];
  history = history.slice(-MAX_HISTORY).map((m) => ({
    role: m && m.role === "assistant" ? "assistant" : "user",
    content: typeof m && typeof m.content === "string"
      ? m.content.slice(0, MAX_HISTORY_MSG_LEN) : ""
  })).filter((m) => m.content);

  const files = await loadContext(env);
  if (!files) return json(request, 500, { error: "NO_DATA_URL" });

  const context = compactContext(files);
  const contextText = JSON.stringify(context).slice(0, 180000);

  const messages = [
    ...history,
    {
      role: "user",
      content: `${question}\n\n[Dữ liệu hệ thống để trả lời - CHỈ dùng dữ liệu này, không dùng kiến thức ngoài]:\n${contextText}`
    }
  ];

  const resp = await fetch("https://api.anthropic.com/v1/messages", {
    method: "POST",
    headers: {
      "x-api-key": env.ANTHROPIC_API_KEY,
      "anthropic-version": "2023-06-01",
      "content-type": "application/json"
    },
    body: JSON.stringify({
      model: env.CLAUDE_MODEL || "claude-haiku-4-5",
      max_tokens: 1200,
      system: buildSystemPrompt(lang),
      messages
    }),
    signal: AbortSignal.timeout(60000)
  });

  if (!resp.ok) {
    return json(request, 502, { error: `CLAUDE_API_${resp.status}` });
  }
  const data = await resp.json();
  const reply = (data.content || []).map((b) => b.text || "").join("").trim();
  return json(request, 200, { reply, lang });
}

export default {
  async fetch(request, env, ctx) {
    ALLOWED_ORIGIN_CFG = ((env && env.ALLOWED_ORIGIN) || "").replace(/\/+$/, "");
    const url = new URL(request.url);
    if (request.method === "OPTIONS") {
      return cors(request, new Response(null, { status: 204 }));
    }
    if (request.method === "POST" && url.pathname === "/chat") {
      try {
        return await handleChat(request, env);
      } catch (e) {
        return json(request, 500, { error: "INTERNAL", detail: String(e && e.message || e).slice(0, 200) });
      }
    }
    return cors(request, new Response("OK - POST /chat", { status: 200 }));
  }
};
