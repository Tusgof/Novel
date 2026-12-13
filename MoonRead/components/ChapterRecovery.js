"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { shortReaderBooks } from "../lib/chapter-routes";

export default function ChapterRecovery({ slugs }) {
  const path = usePathname();
  if (/^\/read\/[^/]+\/?$/.test(path)) return <Link className="pill-btn ghost" href="/chapters">กลับไปสารบัญเรื่องนี้</Link>;
  const alias = path.match(/^\/([^/]+)\/[^/]+\/?$/)?.[1];
  const slug = path.match(/^\/books\/([^/]+)\/read\/[^/]+\/?$/)?.[1] ?? shortReaderBooks[alias];
  return slugs.includes(slug) ? <Link className="pill-btn ghost" href={`/books/${slug}/chapters`}>กลับไปสารบัญเรื่องนี้</Link> : null;
}
