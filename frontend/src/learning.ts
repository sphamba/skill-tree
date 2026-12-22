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

const requiredIds = ({ parent_ids, prerequisite_ids }: Concept) => [
  ...parent_ids,
  ...prerequisite_ids
];

/** Finds the concepts of `missingConcepts` for each concept of a tree. */
function missingFinder({ concepts }: Tree) {
  const byId = new Map(concepts.map(concept => [concept.id, concept]));
  return (concept: Concept): Concept[] => {
    const required = requiredIds(concept).flatMap(id => byId.get(id) ?? []);
    if (!required.some(isBlocking)) return [];
    const known = new Set<number>();
    const waiting = required
      .filter(({ completed }) => completed)
      .flatMap(requiredIds);
    for (let id = waiting.pop(); id !== undefined; id = waiting.pop()) {
      if (known.has(id)) continue;
      known.add(id);
      waiting.push(...requiredIds(byId.get(id)!));
    }
    return required.filter(item => isBlocking(item) && !known.has(item.id));
  };
}

/**
 * The concepts from the sources to complete before this one. A concept that a completed
 * requirement needs, directly or through other concepts, is not missing: the learner
 * showed that they know it.
 */
export const missingConcepts = (tree: Tree, concept: Concept) =>
  missingFinder(tree)(concept);

/**
 * The concepts that the learner can start: not completed, with content, and without
 * missing concepts.
 */
export function availableConcepts(tree: Tree): Concept[] {
  const missing = missingFinder(tree);
  const { themes, concepts } = tree;
  const themeOrder = themes.map(theme => theme.id);
  return concepts
    .filter(
      concept =>
        isCounted(concept) && !concept.completed && !missing(concept).length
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
