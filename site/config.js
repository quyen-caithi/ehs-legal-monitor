/* config.js - Cấu hình phía client. Đổi WORKER_URL sau khi deploy Cloudflare Worker. */
const CONFIG = {
  // URL của Cloudflare Worker đã deploy (xem README, mục "Deploy Cloudflare Worker")
  WORKER_URL: "https://ehs-chat.VUONG-DOMAIN-CUA-BAN.workers.dev",

  // Giới hạn client-side
  MAX_QUESTION_LENGTH: 500,   // độ dài tối đa 1 câu hỏi
  CHAT_COOLDOWN_MS: 3000,     // giãn cách tối thiểu giữa 2 lần gửi
  HISTORY_LENGTH: 6           // số tin nhắn lịch sử gửi kèm (user + assistant)
};
