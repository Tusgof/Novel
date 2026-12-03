"use client";

import { Fragment } from "react";
import { Bookmark, Compass } from "lucide-react";
import ChapterFinder from "./ChapterFinder";
import ChapterRow from "./ChapterRow";
import { bookmarkDestination, earlierChapterDestination } from "../lib/bookmark-links";
import { useReaderStore } from "../lib/reader-store";

export default function ChapterList({ chapters, slug, initialSearch, storyHref }) {
  const store = useReaderStore();
  const progress = store.getProgress(slug);
  const hasBookmarks = store.bookmarksFor(slug).length > 0;
  const marksHref = `${storyHref}?view=bookmarks#book-contents`;
  const bookmarkLink = <a className="toc-discover text-link" href={marksHref}><Bookmark size={16} aria-hidden="true" /> ที่คั่นในเรื่องนี้</a>;
  return (
    <>
      {hasBookmarks ? bookmarkLink : null}
      <ChapterFinder chapters={chapters} initialSearch={initialSearch} renderRows={(filtered, returnChapterId) => (
        <div className="toc-list">
          {filtered.map((chapter) => {
            const reading = progress?.chapterId === chapter.id;
            const destination = progress && !reading && store.isBookmarked(slug, chapter.id)
              ? bookmarkDestination(chapter, progress)
              : earlierChapterDestination(chapter, progress);
            const returnRow = chapter.status === "available" && chapter.id === returnChapterId;
            return <Fragment key={chapter.id}>
              {returnRow ? (
                // Use document navigation to start Discover at the top.
                // eslint-disable-next-line @next/next/no-html-link-for-pages
                <a className="pill-btn ghost toc-discover" href="/" tabIndex={0}><Compass size={16} aria-hidden="true" /> กลับหน้าแรก · ค้นพบ</a>
              ) : null}
              <ChapterRow slug={slug} chapter={chapter} store={store} reading={reading} destination={destination} linkId={`chapter-${chapter.id}`} />
              {returnRow && hasBookmarks ? bookmarkLink : null}
            </Fragment>;
          })}
        </div>
      )} />
    </>
  );
}
