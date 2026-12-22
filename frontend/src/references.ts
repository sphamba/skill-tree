import type { Schemas } from "@/api/client";

/** The part of a reference that the source viewer needs. */
export interface PageReference extends Pick<
  Schemas["Reference"],
  "source_id" | "source_title" | "page_number" | "boxes"
> {
  /** The passages of a draft. The viewer calculates their boxes. */
  passages?: Schemas["DraftReference"][];
}

/** Joins the references to the same page, and keeps their order. */
export function mergeByPage(references: PageReference[]): PageReference[] {
  const pages = new Map<string, PageReference>();
  for (const reference of references) {
    const key = `${reference.source_id}/${reference.page_number}`;
    const page = pages.get(key);
    pages.set(
      key,
      page
        ? {
            ...page,
            boxes: [...page.boxes, ...reference.boxes],
            passages: [...(page.passages ?? []), ...(reference.passages ?? [])]
          }
        : reference
    );
  }
  return [...pages.values()];
}

/** The boxes of the passages and images of a draft on their page. */
export const passageBoxes = (
  { text_boxes, pictures }: Schemas["SourcePage"],
  passages: Schemas["DraftReference"][]
) =>
  passages.flatMap(({ source_image_id, start, length }) => {
    const first = start ?? 0;
    const end = first + (length ?? 0);
    const items: { box: Schemas["Box"] }[] = source_image_id
      ? pictures.filter(({ id }) => id === source_image_id)
      : text_boxes.filter(item => item.start < end && item.end > first);
    return items.map(({ box }) => box);
  });
