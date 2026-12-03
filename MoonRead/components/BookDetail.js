"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { BookOpenText, Heart } from "lucide-react";
import { useReaderStore } from "../lib/reader-store";
import { getBookTitlePair } from "../lib/book-titles";
import { Cover, EmptyState } from "./BookGrid";
import ChapterFinder from "./ChapterFinder";
import ChapterRow from "./ChapterRow";
import { episodeLabel as chLabel } from "../lib/chapter-number";
import { bookSynopsis } from "../lib/book-synopsis";
import { bookmarkDestination, earlierChapterDestination } from "../lib/bookmark-links";

export default function BookDetail({ book, chapters, initialSearch, showBookmarks }) {
  const store = useReaderStore();
  const ready = store.ready;
  const [tab, setTab] = useState(showBookmarks ? "marks" : "toc");
  const contentsTabs = useRef(null);
  const bookmarksPanel = useRef(null);

  useLayoutEffect(() => {
    if (tab !== "marks") return;
    const bottomNav = document.querySelector(".botnav");
    const row = bookmarksPanel.current?.querySelector(".ch-row");
    if (bottomNav?.getClientRects().length && row && row.getBoundingClientRect().bottom > bottomNav.getBoundingClientRect().top - 8) {
      contentsTabs.current?.scrollIntoView({ block: "start", behavior: "instant" });
    }
  }, [tab]);

  const available = chapters.filter((c) => c.status === "available");
  const soon = available.length === 0;
  const saved = store.getProgress(book.slug);
  const prog = saved && available.some((chapter) => chapter.id === saved.chapterId) ? saved : null;

  const firstHref = available[0]?.href;
  const latest = available.at(-1);
  const latestHref = latest?.href;

  const marks = store.bookmarksFor(book.slug);
  const { title, thaiTitle } = getBookTitlePair(book);
  const favorite = store.isFavorite(book.slug);
  const synopsis = bookSynopsis(book);

  return (
    <main className="page shell" id="main-content" tabIndex={-1}>
      <section className="detail-hero">
        <div className="detail-grid">
          <div className="detail-cover"><Cover book={book} sizes="(max-width: 860px) 150px, 220px" priority /></div>
          <div className="detail-info">
            <p className="detail-genre">{(book.tags || []).join(" · ")}</p>
            <h1>{thaiTitle || title}</h1>
            <div className="sub">{[thaiTitle ? title : "", book.author !== "—" ? book.author : ""].filter(Boolean).join(" · ")}</div>
            <div className="detail-stats">
              <div className="st"><b>{soon ? book.summary?.total ?? chapters.length : available.length}</b><span>{soon ? "ตอน (เร็วๆ นี้)" : "ตอนพร้อมอ่าน"}</span></div>
              {latest ? <div className="st"><span>ฉบับไทยถึง</span><b>{chLabel(latest)}</b></div> : null}
              {prog ? <div className="st"><b>{prog.percent}%</b><span>อ่านถึง {chLabel(prog)}</span></div> : null}
            </div>
          </div>
          <div className="detail-reading">
            {synopsis ? <details className="detail-synopsis">
              <summary><span className="detail-preview">{synopsis}</span><span className="text-link synopsis-toggle">เรื่องย่อฉบับเต็ม</span></summary>
              <div className="section about"><p>{synopsis}</p></div>
            </details> : firstHref ? <p className="detail-preview">เรื่องนี้ยังไม่มีเรื่องย่อ · <a className="text-link" href={`${firstHref}?review=1`}>เปิดตัวอย่างตอนแรก</a></p> : null}
            <div className="detail-actions">
              {soon ? null : prog ? (
                <>
                  <a className="pill-btn primary" href={prog.href}><BookOpenText size={18} /> อ่านต่อ {chLabel(prog)}</a>
                  {firstHref ? <a className="pill-btn ghost" href={`${firstHref}?start=1`}>เริ่มใหม่จากตอนแรก</a> : null}
                </>
              ) : (
                <>
                  {firstHref ? <a className="pill-btn primary" href={firstHref}><BookOpenText size={18} /> เริ่มอ่าน</a> : null}
                  {latestHref ? <a className="pill-btn ghost" href={latestHref}>อ่านตอนล่าสุด</a> : null}
                </>
              )}
              <button className="pill-btn ghost" type="button" disabled={!ready} aria-pressed={favorite} onClick={() => store.toggleFavorite(book.slug)}><Heart size={17} fill={favorite ? "currentColor" : "none"} /> {favorite ? "บันทึกแล้ว" : "บันทึกเรื่องโปรด"}</button>
              {!soon ? <a className="pill-btn ghost" href="#book-contents" onClick={() => setTab("toc")}>ดูสารบัญ</a> : null}
            </div>
          </div>
        </div>
      </section>

      {soon ? (
        <EmptyState art="cat-sleeping" title="กำลังเตรียมแปล">
          เรื่องนี้ยังไม่มีตอนที่พร้อมอ่าน
        </EmptyState>
      ) : (
        <>
          <div ref={contentsTabs} className="tabs" id="book-contents" tabIndex={-1}>
            <button className={`tab${tab === "toc" ? " on" : ""}`} aria-pressed={tab === "toc"} onClick={() => setTab("toc")}>สารบัญ</button>
            <button className={`tab${tab === "marks" ? " on" : ""}`} disabled={!ready} aria-pressed={tab === "marks"} onClick={() => setTab("marks")}>ที่คั่น{marks.length ? ` (${marks.length})` : ""}</button>
          </div>

          {tab === "toc" && (
            <div className="section" style={{ marginTop: 20 }}>
              <ChapterFinder chapters={chapters} initialSearch={initialSearch} renderRows={(filtered) => (
                <div className="toc-list">{filtered.map((c) => (
                  <ChapterRow key={c.id} slug={book.slug} chapter={c} store={store} reading={prog?.chapterId === c.id} destination={earlierChapterDestination(c, prog)} />
                ))}</div>
              )} />
            </div>
          )}

          {tab === "marks" && (
            <div ref={bookmarksPanel} className="section" style={{ marginTop: 20 }}>
              {!ready ? <p role="status">กำลังเปิดที่คั่น…</p> : marks.length ? (
                <div className="toc-list">
                  {marks.map((m) => {
                    const c = chapters.find((x) => x.id === m.id && x.status === "available");
                    return c ? <ChapterRow key={m.id} slug={book.slug} chapter={c} store={store} reading={prog?.chapterId === m.id} destination={bookmarkDestination({ ...m, href: c.href }, prog)} /> : null;
                  })}
                </div>
              ) : (
                <EmptyState art="cat-sleeping" title="ยังไม่มีที่คั่น">แตะไอคอนคั่นหน้าข้างตอนใดก็ได้ เพื่อบันทึกไว้กลับมาอ่านภายหลัง</EmptyState>
              )}
            </div>
          )}
        </>
      )}
    </main>
  );
}
