/* app.js - Logic giao diện EHS Legal & Incident Monitor. Chữ giao diện nằm trong i18n.js. */
/* global CONFIG, I18N */
(function () {
  "use strict";

  var LANG_KEY = "ehs_lang";
  var TABS = ["legal", "trends", "accidents", "incidents"];
  var DATE_KEY = { legal: "ngay_ban_hanh", trends: "ngay_thu_thap", accidents: "ngay", incidents: "ngay" };
  var TIME_RANGE_DAYS = { week: 7, month: 31, m3: 92, m12: 366 };

  var state = {
    lang: localStorage.getItem(LANG_KEY) || "vi",
    tab: "legal",
    sortDesc: true,
    data: { legal: null, trends: null, accidents: null, incidents: null },
    filters: {
      legal: { q: "", lv: "all", time: "all" },
      trends: { q: "", lv: "all", time: "all" },
      accidents: { q: "", lv: "all", time: "all" },
      incidents: { q: "", lv: "all", time: "all" }
    },
    chat: { messages: [], busy: false, lastSend: 0 }
  };
  if (!I18N[state.lang]) state.lang = "vi";

  // Cấu trúc cột mỗi tab: [key, loai] với loai: "plain"|"loc"|"date"|"lv"|"type"|"link"
  var COLS = {
    legal: [["ten_van_ban", "plain"], ["so_hieu", "plain"], ["co_quan_ban_hanh", "plain"],
            ["ngay_ban_hanh", "date"], ["ngay_hieu_luc", "date"], ["linh_vuc", "lv"],
            ["tom_tat", "loc"], ["anh_huong_vendor", "loc"], ["link_goc", "link"]],
    trends: [["tieu_de", "plain"], ["mo_ta", "loc"], ["moc_thoi_gian", "plain"],
             ["linh_vuc", "lv"], ["link_goc", "link"]],
    accidents: [["ngay", "date"], ["dia_diem", "plain"], ["nganh", "plain"],
                ["thiet_hai", "loc"], ["nguyen_so_bo", "loc"], ["bai_hoc", "loc"], ["link_goc", "link"]],
    incidents: [["ngay", "date"], ["dia_diem", "plain"], ["loai", "type"], ["mo_ta", "loc"],
                ["muc_do", "loc"], ["nguyen_so_bo", "loc"], ["bai_hoc", "loc"], ["link_goc", "link"]]
  };

  function t(key, vars) {
    var s = I18N[state.lang][key];
    if (s === undefined) s = I18N.vi[key];
    if (typeof s !== "string") return key;
    Object.keys(vars || {}).forEach(function (k) {
      s = s.split("{" + k + "}").join(vars[k]);
    });
    return s;
  }

  function locValue(field) {
    // Trả {text, original} - thiếu bản dịch theo lang -> dùng bản vi + nhãn "(bản gốc tiếng Việt)"
    if (field && typeof field === "object" && !Array.isArray(field)) {
      var v = field[state.lang];
      if (typeof v === "string" && v.trim()) return { text: v, original: false };
      return { text: field.vi || "", original: state.lang !== "vi" };
    }
    return { text: field == null ? "" : String(field), original: false };
  }

  function itemDate(item) {
    var d = item[DATE_KEY[state.tab]] || item.ngay_thu_thap || "";
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
    return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
  }

  function fmtDate(d) {
    if (!d) return "";
    return d.toLocaleDateString(I18N[state.lang].locale, { year: "numeric", month: "2-digit", day: "2-digit" });
  }
  function fmtDateTime(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return iso;
    return d.toLocaleString(I18N[state.lang].locale, { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function linkify(s) {
    return esc(s).replace(/(https?:\/\/[^\s<]+)/g, function (m) {
      return '<a href="' + m + '" target="_blank" rel="noopener">' + m + "</a>";
    });
  }

  // ------------------------------------------------------------ tải dữ liệu
  function loadJson(name) {
    var urls = ["data/" + name, "../data/" + name];
    return urls.reduce(function (p, u) {
      return p.catch(function () {
        return fetch(u).then(function (r) {
          if (!r.ok) throw new Error(u + " -> " + r.status);
          return r.json();
        });
      });
    }, Promise.reject());
  }

  function loadData() {
    return Promise.all(TABS.map(function (n) {
      return loadJson(n + ".json").then(function (j) { state.data[n] = j; });
    })).catch(function () { /* hiển thị trong render */ });
  }

  // ------------------------------------------------------------ áp dụng i18n
  function applyI18n() {
    document.documentElement.lang = state.lang;
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      el.textContent = t(el.getAttribute("data-i18n"));
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach(function (el) {
      el.placeholder = t(el.getAttribute("data-i18n-placeholder"));
    });
    // bộ chọn lĩnh vực
    var lv = document.getElementById("linhVucFilter");
    var cur = lv.value || "all";
    lv.innerHTML = "";
    var optAll = document.createElement("option");
    optAll.value = "all"; optAll.textContent = t("linh_vuc_all");
    lv.appendChild(optAll);
    Object.keys(I18N.vi.linh_vuc_labels).forEach(function (code) {
      var o = document.createElement("option");
      o.value = code;
      o.textContent = I18N[state.lang].linh_vuc_labels[code] || I18N.vi.linh_vuc_labels[code];
      lv.appendChild(o);
    });
    lv.value = cur;
    // bộ lọc thời gian
    var tf = document.getElementById("timeFilter");
    var curT = tf.value || "all";
    tf.options[0].textContent = t("time_all");
    tf.options[1].textContent = t("time_week");
    tf.options[2].textContent = t("time_month");
    tf.options[3].textContent = t("time_m3");
    tf.options[4].textContent = t("time_m12");
    tf.value = curT;
    document.getElementById("sortBtn").textContent = t(state.sortDesc ? "sort_desc" : "sort_asc");
    // nút ngôn ngữ
    document.querySelectorAll(".lang-btn").forEach(function (b) {
      b.classList.toggle("active", b.dataset.lang === state.lang);
    });
  }

  // ------------------------------------------------------------ bảng dữ liệu
  function renderMeta() {
    var times = TABS.map(function (n) {
      return state.data[n] ? state.data[n].cap_nhat_lan_cuoi : null;
    }).filter(Boolean).sort();
    document.getElementById("lastUpdate").textContent =
      t("last_update", { date: times.length ? fmtDateTime(times[times.length - 1]) : "-" });
    // cảnh báo nguồn lỗi
    var box = document.getElementById("sourceAlerts");
    box.innerHTML = "";
    var seen = {};
    TABS.forEach(function (n) {
      var d = state.data[n];
      if (!d) return;
      (d.nguon_loi || []).forEach(function (e) {
        var key = e.nguon + "|" + e.ngay;
        if (seen[key]) return;
        seen[key] = true;
        var div = document.createElement("div");
        div.className = "source-alert";
        div.textContent = t("source_warning", { name: e.nguon, date: e.ngay });
        box.appendChild(div);
      });
    });
  }

  function filteredItems() {
    var f = state.filters[state.tab];
    var data = state.data[state.tab];
    var muc = data && data.muc ? data.muc.slice() : [];
    var q = f.q.toLowerCase();
    var lvf = document.getElementById("linhVucFilter").value;
    var tOpt = document.getElementById("timeFilter").value;
    var now = new Date();
    var out = muc.filter(function (it) {
      // thời gian
      if (tOpt !== "all") {
        var d = itemDate(it);
        if (!d || (now - d) / 86400000 > TIME_RANGE_DAYS[tOpt]) return false;
      }
      // lĩnh vực
      if (lvf !== "all" && !(it.linh_vuc || []).includes(lvf)) return false;
      // tìm kiếm
      if (q) {
        var hay = "";
        COLS[state.tab].forEach(function (c) {
          var v = it[c[0]];
          if (v && typeof v === "object") hay += " " + (v.vi || "") + " " + (v[state.lang] || "");
          else hay += " " + (v == null ? "" : v);
        });
        if (hay.toLowerCase().indexOf(q) === -1) return false;
      }
      return true;
    });
    out.sort(function (a, b) {
      var da = itemDate(a), db = itemDate(b);
      var ta = da ? da.getTime() : 0, tb = db ? db.getTime() : 0;
      return state.sortDesc ? tb - ta : ta - tb;
    });
    return out;
  }

  function cellHtml(it, colKey, colType) {
    var val = it[colKey];
    if (colType === "date") return esc(fmtDate(itemDate(it)));
    if (colType === "lv") {
      var codes = Array.isArray(val) ? val : [];
      return codes.map(function (c) {
        return esc(I18N[state.lang].linh_vuc_labels[c] || I18N.vi.linh_vuc_labels[c] || c);
      }).join(", ");
    }
    if (colType === "type") {
      return esc(I18N[state.lang].incident_types[val] || I18N.vi.incident_types[val] || val || "");
    }
    if (colType === "link") {
      if (!val) return "";
      return '<a class="src-link" href="' + esc(val) + '" target="_blank" rel="noopener">' +
        esc(t("open_link")) + "</a>";
    }
    if (colType === "loc") {
      var lv = locValue(val);
      var text = esc(lv.text);
      var mark = lv.original ? ' <span class="orig-mark">' + esc(t("vi_original")) + "</span>" : "";
      return text + mark;
    }
    return esc(val == null ? "" : val);
  }

  function renderTable() {
    var tbl = document.getElementById("dataTable");
    var thead = tbl.querySelector("thead");
    var tbody = tbl.querySelector("tbody");
    var noData = document.getElementById("noData");
    var cols = COLS[state.tab];
    var items = filteredItems();

    thead.innerHTML = "<tr>" + cols.map(function (c, i) {
      return "<th>" + esc(t("cols")[state.tab][i]) + "</th>";
    }).join("") + "</tr>";

    tbody.innerHTML = items.map(function (it) {
      var isNew = false;
      var d = itemDate(it);
      if (d) isNew = (new Date() - d) / 86400000 <= 7;
      return "<tr>" + cols.map(function (c) {
        var html = cellHtml(it, c[0], c[1]);
        if (c[1] === "date" && isNew) {
          html += ' <span class="badge-new">' + esc(t("new_label")) + "</span>";
        }
        if (it.mau === true) {
          html += ' <span class="badge-new badge-mau">' + esc(t("du_lieu_mau")) + "</span>";
        }
        return "<td>" + html + "</td>";
      }).join("") + "</tr>";
    }).join("");

    noData.hidden = items.length > 0;
    noData.textContent = t("no_data");
  }

  function renderAll() {
    applyI18n();
    renderMeta();
    renderTable();
    renderChatStatic();
  }

  // ------------------------------------------------------------ xuất CSV
  function exportCsv() {
    var cols = COLS[state.tab];
    var items = filteredItems();
    var head = t("cols")[state.tab];
    var rows = [head];
    items.forEach(function (it) {
      rows.push(cols.map(function (c) {
        var val = it[c[0]];
        if (c[1] === "date") return fmtDate(itemDate(it));
        if (c[1] === "lv") {
          var codes = Array.isArray(val) ? val : [];
          return codes.map(function (x) {
            return I18N[state.lang].linh_vuc_labels[x] || I18N.vi.linh_vuc_labels[x] || x;
          }).join("; ");
        }
        if (c[1] === "type") return I18N[state.lang].incident_types[val] || I18N.vi.incident_types[val] || val || "";
        if (c[1] === "loc") return locValue(val).text;
        return val == null ? "" : String(val);
      }));
    });
    var csv = "\uFEFF" + rows.map(function (r) {
      return r.map(function (cell) {
        return '"' + String(cell).replace(/"/g, '""') + '"';
      }).join(",");
    }).join("\r\n");
    var blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = state.tab + "_" + new Date().toISOString().slice(0, 10) + ".csv";
    a.click();
    URL.revokeObjectURL(a.href);
  }

  // ------------------------------------------------------------ chat
  function renderChatStatic() {
    // câu hỏi gợi ý theo ngôn ngữ
    var box = document.getElementById("chatSuggestions");
    box.innerHTML = "";
    I18N[state.lang].chat_suggested.forEach(function (q) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "chip";
      b.textContent = q;
      b.addEventListener("click", function () {
        document.getElementById("chatText").value = q;
        document.getElementById("chatForm").dispatchEvent(new Event("submit"));
      });
      box.appendChild(b);
    });
    renderChatMessages();
  }

  function renderChatMessages() {
    var box = document.getElementById("chatMessages");
    if (!state.chat.messages.length) {
      box.innerHTML = '<div class="bubble bubble-bot">' + esc(t("chat_hello")) + "</div>";
      return;
    }
    box.innerHTML = state.chat.messages.map(function (m) {
      var cls = m.role === "user" ? "bubble bubble-user" : "bubble bubble-bot";
      var body = m.role === "user" ? esc(m.content) : linkify(m.content);
      return '<div class="' + cls + '">' + body + "</div>";
    }).join("");
    box.scrollTop = box.scrollHeight;
  }

  function chatSend(question) {
    var trimmed = question.trim();
    if (!trimmed || state.chat.busy) return;
    var nowMs = Date.now();
    if (nowMs - state.chat.lastSend < CONFIG.CHAT_COOLDOWN_MS) {
      state.chat.messages.push({ role: "assistant", content: t("chat_too_fast") });
      renderChatMessages();
      return;
    }
    if (trimmed.length > CONFIG.MAX_QUESTION_LENGTH) {
      trimmed = trimmed.slice(0, CONFIG.MAX_QUESTION_LENGTH);
    }
    state.chat.lastSend = nowMs;
    state.chat.busy = true;
    document.getElementById("chatSendBtn").disabled = true;
    state.chat.messages.push({ role: "user", content: trimmed });
    state.chat.messages.push({ role: "assistant", content: t("chat_thinking") });
    renderChatMessages();

    var history = state.chat.messages
      .filter(function (m) { return m.role === "user" || m.content !== t("chat_thinking"); })
      .slice(-CONFIG.HISTORY_LENGTH - 1, -1)
      .map(function (m) { return { role: m.role, content: m.content }; });

    fetch(CONFIG.WORKER_URL.replace(/\/+$/, "") + "/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: trimmed, lang: state.lang, history: history })
    }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (j) {
      // bỏ bubble "đang tìm"
      state.chat.messages = state.chat.messages.filter(function (m) { return m.content !== t("chat_thinking"); });
      state.chat.messages.push({ role: "assistant", content: (j && j.reply) || t("chat_error") });
    }).catch(function () {
      state.chat.messages = state.chat.messages.filter(function (m) { return m.content !== t("chat_thinking"); });
      state.chat.messages.push({ role: "assistant", content: t("chat_error") });
    }).finally(function () {
      state.chat.busy = false;
      document.getElementById("chatSendBtn").disabled = false;
      renderChatMessages();
    });
  }

  // ------------------------------------------------------------ sự kiện
  document.getElementById("langSwitch").addEventListener("click", function (e) {
    var btn = e.target.closest(".lang-btn");
    if (!btn) return;
    state.lang = btn.dataset.lang;
    localStorage.setItem(LANG_KEY, state.lang);
    renderAll();
  });

  document.getElementById("tabs").addEventListener("click", function (e) {
    var btn = e.target.closest(".tab-btn");
    if (!btn) return;
    state.tab = btn.dataset.tab;
    document.querySelectorAll(".tab-btn").forEach(function (b) {
      b.classList.toggle("active", b.dataset.tab === state.tab);
    });
    // đặt lại bộ lọc lĩnh vực theo giá trị đã lưu của tab này
    document.getElementById("linhVucFilter").value = state.filters[state.tab].lv || "all";
    document.getElementById("timeFilter").value = state.filters[state.tab].time || "all";
    document.getElementById("searchBox").value = state.filters[state.tab].q || "";
    renderTable();
  });

  document.getElementById("searchBox").addEventListener("input", function (e) {
    state.filters[state.tab].q = e.target.value;
    renderTable();
  });
  document.getElementById("linhVucFilter").addEventListener("change", function (e) {
    state.filters[state.tab].lv = e.target.value;
    renderTable();
  });
  document.getElementById("timeFilter").addEventListener("change", function (e) {
    state.filters[state.tab].time = e.target.value;
    renderTable();
  });
  document.getElementById("sortBtn").addEventListener("click", function () {
    state.sortDesc = !state.sortDesc;
    document.getElementById("sortBtn").textContent = t(state.sortDesc ? "sort_desc" : "sort_asc");
    renderTable();
  });
  document.getElementById("exportBtn").addEventListener("click", exportCsv);

  document.getElementById("chatForm").addEventListener("submit", function (e) {
    e.preventDefault();
    var box = document.getElementById("chatText");
    chatSend(box.value);
    box.value = "";
  });
  document.getElementById("clearChatBtn").addEventListener("click", function () {
    state.chat.messages = [];
    renderChatMessages();
  });

  // ------------------------------------------------------------ khởi động
  loadData().then(renderAll);
  renderAll();
})();
