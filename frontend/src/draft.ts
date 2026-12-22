import type { Schemas } from "@/api/client";
import { themeClass } from "@/learning";
import type { PageReference } from "@/references";
import { plural } from "@/text";
import type { Key, TreeConcept, TreeTheme } from "@/tree";

type SubjectTree = Schemas["SubjectTree"];
type Details = Schemas["IngestionDetails"];

/** The subject with the draft. The keys are those of the draft, for example c42 and nc3. */
export function draftTree(
  tree: SubjectTree,
  { draft }: Pick<Details, "draft">
): { themes: TreeTheme[]; concepts: TreeConcept[] } {
  const withExercises = new Set(draft.exercises.map(({ concept }) => concept));
  const concepts = [
    ...tree.concepts.map((concept): TreeConcept => {
      const id = `c${concept.id}`;
      const edit = draft.edits[id];
      return {
        id,
        theme: `t${concept.theme_id}`,
        title: edit?.title ?? concept.title,
        icon: concept.icon,
        requires: [
          ...new Set([
            ...[...concept.parent_ids, ...concept.prerequisite_ids].map(
              required => `c${required}`
            ),
            ...(edit?.requires ?? [])
          ])
        ],
        status:
          edit || withExercises.has(id)
            ? "changed"
            : concept.from_sources
              ? "existing"
              : "outside"
      };
    }),
    ...Object.entries(draft.concepts).map(
      ([id, { theme, title, requires, from_sources }]): TreeConcept => ({
        id,
        theme,
        title,
        requires,
        status: from_sources ? "new" : "outside"
      })
    )
  ];
  const added = new Map<Key, number>();
  for (const { theme, status } of concepts) {
    if (status === "new") added.set(theme, (added.get(theme) ?? 0) + 1);
  }
  const themes = [
    ...tree.themes.map(({ id, title, icon }): TreeTheme => {
      const count = added.get(`t${id}`);
      return {
        id: `t${id}`,
        title,
        icon,
        ...(count && { note: `${count} new` })
      };
    }),
    ...Object.entries(draft.themes).map(([id, title]) => ({
      id,
      title,
      note: "New"
    }))
  ];
  return { themes, concepts };
}

export type DraftView = ReturnType<typeof draftTree>;

/** What the draft changes in a concept of the subject. */
export function changedParts(
  { draft, approved }: Pick<Details, "draft" | "approved">,
  id: Key
) {
  const edit = draft.edits[id];
  const before = approved[id];
  return {
    title: !!edit?.title && edit.title !== before?.title,
    description:
      !!edit?.description && edit.description !== before?.description,
    explained: !!edit?.from_sources && before?.from_sources === false,
    requirements: !!edit?.requires.some(
      required => !before?.requires.includes(required)
    ),
    sources: !!edit?.references.length,
    exercises: draft.exercises.some(({ concept }) => concept === id)
  };
}

const PART_NAMES = {
  title: "title",
  description: "description",
  explained: "explained by the document",
  requirements: "requirements",
  sources: "sources",
  exercises: "exercises"
};

/** The changes of the draft as lists, with a short text for each concept. */
export function draftChanges(
  { themes, concepts }: DraftView,
  details: Details
) {
  const { draft } = details;
  const themeTitles = new Map(themes.map(({ id, title }) => [id, title]));
  const exercises = Map.groupBy(draft.exercises, ({ concept }) => concept);
  const inTheme = (concept: TreeConcept) => {
    const count = exercises.get(`${concept.id}`)?.length;
    return [
      themeTitles.get(concept.theme),
      count && `${plural(count, "exercise")} from the document`
    ]
      .filter(Boolean)
      .join(". ");
  };
  const parts = ({ id }: TreeConcept) => {
    const changed = changedParts(details, id);
    const text = (Object.keys(PART_NAMES) as (keyof typeof PART_NAMES)[])
      .filter(part => changed[part])
      .map(part => PART_NAMES[part])
      .join(", ");
    return text.charAt(0).toUpperCase() + text.slice(1);
  };
  const list = (
    status: TreeConcept["status"],
    caption: (concept: TreeConcept) => string
  ) =>
    concepts
      .filter(
        concept =>
          concept.status === status &&
          (status === "changed" || concept.id in draft.concepts)
      )
      .map(concept => ({ concept, caption: caption(concept) }));
  return {
    changed: list("changed", parts),
    new: list("new", inTheme),
    mentioned: list("outside", inTheme)
  };
}

/** The passages of the draft as references that `ReferenceList` can show. */
export const draftReferences = (
  references: Schemas["DraftReference"][],
  source: { id: number; title: string }
): PageReference[] =>
  references.map(reference => ({
    source_id: source.id,
    source_title: source.title,
    page_number: reference.page_number,
    boxes: [],
    passages: [reference]
  }));

export interface DraftConceptDetails {
  concept: TreeConcept;
  /** The title of the theme. */
  theme: string;
  /** The color class of the theme. */
  color: string;
  description: string;
  /** The present title and description, if the draft changes them. */
  before: { title?: string | undefined; description?: string | undefined };
  /** The first document that explains the concept is the one of the draft. */
  isExplained: boolean;
  requires: { concept: TreeConcept; isNew: boolean }[];
  exercises: Schemas["DraftExercise"][];
  references: Schemas["DraftReference"][];
  /** The id of a concept that is in the subject. */
  presentId?: number | undefined;
}

/** The content of the panel of a concept, or undefined if the concept is not in the tree. */
export function draftConcept(
  { themes, concepts }: DraftView,
  tree: SubjectTree,
  details: Details,
  id: Key | undefined
): DraftConceptDetails | undefined {
  const concept = concepts.find(item => item.id === id);
  if (!concept || id === undefined) return undefined;
  const { draft, approved } = details;
  const added = draft.concepts[id];
  const edit = draft.edits[id];
  const present = tree.concepts.find(item => `c${item.id}` === id);
  const changed = changedParts(details, id);
  const position = themes.findIndex(theme => theme.id === concept.theme);
  return {
    concept,
    theme: themes[position]?.title ?? "",
    color: themeClass(position),
    description:
      added?.description ?? edit?.description ?? present?.description ?? "",
    before: {
      title: changed.title ? approved[id]?.title : undefined,
      description: changed.description ? approved[id]?.description : undefined
    },
    isExplained: changed.explained,
    requires: concepts
      .filter(item => concept.requires.includes(item.id))
      .map(item => ({
        concept: item,
        isNew:
          !!edit?.requires.includes(`${item.id}`) &&
          !approved[id]?.requires.includes(`${item.id}`)
      })),
    exercises: draft.exercises.filter(exercise => exercise.concept === id),
    references: (added ?? edit)?.references ?? [],
    presentId: present?.id
  };
}
