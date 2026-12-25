const LONGEST = 2000;   // enough to read small print, and a tenth of a phone photo's size

/** Any picture the browser can open, as an upright JPEG of a sensible size. */
export async function shrink(file: File): Promise<Blob> {
  let picture: ImageBitmap;
  try { picture = await createImageBitmap(file); }
  catch { throw new Error("This picture could not be opened. Use a JPG or PNG photo."); }
  const scale = Math.min(1, LONGEST / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(picture.width * scale)); canvas.height = Math.max(1, Math.round(picture.height * scale));
  const c = canvas.getContext("2d")!;
  c.fillStyle = "#fff"; c.fillRect(0, 0, canvas.width, canvas.height);   // a see-through PNG would turn black
  c.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  return new Promise((done, fail) => canvas.toBlob((b) => (b ? done(b) : fail(new Error("This picture could not be opened. Use a JPG or PNG photo."))), "image/jpeg", .88));
}
