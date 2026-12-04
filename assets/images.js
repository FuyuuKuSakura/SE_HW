/* 商品图片资源。21 张原始商品图 + 12 张补充商品图，路径相对当前脚本解析，兼容 /app、/app/ 与 file://。 */
(() => {
  const base = new URL('.', document.currentScript.src);
  window.IMG = {
    "i1": new URL("img/i1.jpg", base).href,
    "i2": new URL("img/i2.jpg", base).href,
    "i3": new URL("img/i3.jpg", base).href,
    "i4": new URL("img/i4.jpg", base).href,
    "i5": new URL("img/i5.jpg", base).href,
    "i6": new URL("img/i6.jpg", base).href,
    "i7": new URL("img/i7.jpg", base).href,
    "i8": new URL("img/i8.jpg", base).href,
    "i9": new URL("img/i9.jpg", base).href,
    "i10": new URL("img/i10.jpg", base).href,
    "i11": new URL("img/i11.jpg", base).href,
    "i12": new URL("img/i12.jpg", base).href,
    "i13": new URL("img/i13.jpg", base).href,
    "i14": new URL("img/i14.jpg", base).href,
    "i15": new URL("img/i15.jpg", base).href,
    "i16": new URL("img/i16.jpg", base).href,
    "i17": new URL("img/i17.jpg", base).href,
    "i18": new URL("img/i18.jpg", base).href,
    "i19": new URL("img/i19.jpg", base).href,
    "i20": new URL("img/i20.jpg", base).href,
    "i21": new URL("img/i21.jpg", base).href,
    "i22": new URL("img/i22.jpg", base).href,
    "i23": new URL("img/i23.jpg", base).href,
    "i24": new URL("img/i24.jpg", base).href,
    "i25": new URL("img/i25.jpg", base).href,
    "i26": new URL("img/i26.jpg", base).href,
    "i27": new URL("img/i27.jpg", base).href,
    "i28": new URL("img/i28.jpg", base).href,
    "i29": new URL("img/i29.jpg", base).href,
    "i30": new URL("img/i30.jpg", base).href,
    "i31": new URL("img/i31.jpg", base).href,
    "i32": new URL("img/i32.jpg", base).href,
    "i33": new URL("img/i33.jpg", base).href
  };
})();
