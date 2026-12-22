import type { Schemas } from "@/api/client";

/** The part of a reference that the source viewer needs. */
export type PageReference = Pick<
  Schemas["Reference"],
  "source_id" | "source_title" | "page_number" | "boxes"
>;

/** Joins the references to the same page, and keeps their order. */
export function mergeByPage(references: PageReference[]): PageReference[] {
  const pages = new Map<string, PageReference>();
  for (const reference of references) {
    const key = `${reference.source_id}/${reference.page_number}`;
    const page = pages.get(key);
    pages.set(
      key,
      page ? { ...page, boxes: [...page.boxes, ...reference.boxes] } : reference
    );
  }
  return [...pages.values()];
}
