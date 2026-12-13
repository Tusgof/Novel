export const shortReaderBooks = {
  gacha: "a-gacha-addicts-fusionpunk-life",
  investing: "investing-in-my-crippled-wife",
};

// Use the stable manifest number, never the display number parsed from a title.
export function withReaderHref(slug, chapter) {
  const alias = Object.keys(shortReaderBooks).find((key) => shortReaderBooks[key] === slug);
  if (!alias || chapter?.status !== "available") return chapter;
  return { ...chapter, href: `/${alias}/${chapter.number}` };
}
