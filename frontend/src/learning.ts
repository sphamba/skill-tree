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

/**
 * The concepts that the learner can start: not completed, and all required concepts
 * are completed. The app cannot teach concepts outside the sources, so they are not in
 * the result and do not block other concepts.
 */
export function availableConcepts({ themes, concepts }: Tree): Concept[] {
  const blocking = new Set(
    concepts
      .filter(concept => concept.from_sources && !concept.completed)
      .map(concept => concept.id)
  );
  const themeOrder = themes.map(theme => theme.id);
  return concepts
    .filter(
      ({ id, parent_ids, prerequisite_ids }) =>
        blocking.has(id) &&
        ![...parent_ids, ...prerequisite_ids].some(required =>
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
    tree.concepts.map(({ id, completed, from_sources }) => [
      id,
      completed
        ? ("completed" as const)
        : !from_sources
          ? ("outside" as const)
          : available.has(id)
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
    ({ id, from_sources, completed }) =>
      from_sources &&
      !completed &&
      (parent_ids.includes(id) || prerequisite_ids.includes(id))
  );
