import { chapterNumber } from "./chapter-number";

export const rereadLabel = "อ่านทวน · เก็บจุดอ่านเดิม";

export function opensEarlierChapter(chapter, progress) {
  return Boolean(progress && chapter.id !== progress.chapterId && chapterNumber(chapter) < chapterNumber(progress));
}

export function earlierChapterDestination(chapter, progress) {
  if (!opensEarlierChapter(chapter, progress)) return undefined;
  return { href: `${chapter.href}?previous=1`, label: rereadLabel };
}

export function shouldReviewBookmark(bookmark, progress) {
  if (!progress) return false;
  if (progress.chapterId !== bookmark.id) return true;
  const marked = bookmark.position;
  const saved = progress.position;
  if (!saved) return Boolean(marked || progress.percent > 0);
  return marked?.block !== saved.block || marked?.fraction !== saved.fraction;
}

export function bookmarkDestination(bookmark, progress) {
  const review = shouldReviewBookmark(bookmark, progress);
  return {
    href: `${bookmark.href}?${review ? "review" : "bookmark"}=1`,
    label: review ? rereadLabel : "อ่านจากที่คั่น",
  };
}
