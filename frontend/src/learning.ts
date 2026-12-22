import type { Schemas } from "@/api/client";

type Subject = Schemas["SubjectProgress"];
type Tree = Schemas["SubjectTree"];
type Concept = Schemas["ConceptNode"];

/** The CSS class that sets the colors of a theme from its position in the subject. */
export const themeClass = (position: number) => `theme-${(position % 5) + 1}`;

/**
 * The CSS class for the color of a subject. It uses the id, so that the color
 * does not change when the user sorts the list.
 */
export const subjectClass = ({ id }: Pick<Subject, "id">) => themeClass(id - 1);

export function subjectProgress({ themes }: Pick<Subject, "themes">) {
  let concepts = 0;
  let completed = 0;
  for (const theme of themes) {
    concepts += theme.concepts;
    completed += theme.concepts_completed;
  }
  return { concepts, completed, ratio: concepts ? completed / concepts : 0 };
}

/** The progress counts a concept without a source only if it has exercises. */
export const isCounted = ({ from_sources, exercises }: Concept) =>
  from_sources || exercises > 0;

/**
 * A concept without a source never blocks other concepts. Thus, a request for its
 * content does not lock a concept that was available.
 */
const isBlocking = ({ from_sources, completed }: Concept) =>
  from_sources && !completed;

/**
 * The concepts that the learner can start: not completed, with content, and without
 * a required concept that blocks them.
 */
export function availableConcepts({ themes, concepts }: Tree): Concept[] {
  const blocking = new Set(concepts.filter(isBlocking).map(({ id }) => id));
  const themeOrder = themes.map(theme => theme.id);
  return concepts
    .filter(
      concept =>
        isCounted(concept) &&
        !concept.completed &&
        ![...concept.parent_ids, ...concept.prerequisite_ids].some(required =>
          blocking.has(required)
        )
    )
    .sort(
      (a, b) =>
        themeOrder.indexOf(a.theme_id) - themeOrder.indexOf(b.theme_id) ||
        a.id - b.id
    );
}

/** The status of each concept for the learner. */
export function conceptStatuses(tree: Tree) {
  const available = new Set(availableConcepts(tree).map(({ id }) => id));
  return new Map(
    tree.concepts.map(concept => [
      concept.id,
      concept.completed
        ? ("completed" as const)
        : !isCounted(concept)
          ? ("outside" as const)
          : available.has(concept.id)
            ? ("available" as const)
            : ("locked" as const)
    ])
  );
}

/** The concept to learn next, or undefined if the subject is complete or empty. */
export const nextConcept = (tree: Tree): Concept | undefined =>
  availableConcepts(tree)[0];

/** The concepts from the sources to complete before this one. */
export const missingConcepts = (
  { concepts }: Tree,
  { parent_ids, prerequisite_ids }: Concept
) =>
  concepts.filter(
    concept =>
      isBlocking(concept) &&
      (parent_ids.includes(concept.id) || prerequisite_ids.includes(concept.id))
  );
