/* 头像资源。由 base64 拆出，路径相对当前脚本解析。 */
(() => {
  const base = new URL('.', document.currentScript.src);
  window.AVATAR = new URL("avatar/naiwa.png", base).href;
  window.AVATAR_FULL = new URL("avatar/naiwa-full.png", base).href;
})();
