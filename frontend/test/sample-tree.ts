import type { Schemas } from "@/api/client";

const topics = [
  "Vectors",
  "Matrices",
  "Vector spaces",
  "Determinants",
  "Eigenvalues and eigenvectors",
  "Inner product spaces and orthogonality",
  "Matrix decompositions",
  "Linear systems",
  "Numerical methods for large sparse systems",
  "Quadratic forms",
  "Linear maps",
  "Applications in data analysis"
];
const parts = [
  "Definition",
  "Geometric meaning",
  "Properties and rules for calculations",
  "Existence and uniqueness",
  "Examples in the plane",
  "Relation between the algebraic and the geometric point of view",
  "Main theorem",
  "Algorithm",
  "Error analysis",
  "Counterexamples",
  "Generalization to infinite-dimensional spaces",
  "Computational cost"
];

/** Makes a tree with links that look like real ones. The same input gives the same tree. */
export function sampleTree(
  conceptCount: number,
  themeCount: number
): Schemas["SubjectTree"] {
  let seed = conceptCount * 31 + themeCount;
  const random = (max: number) => {
    seed = (seed * 16807) % 2147483647;
    return seed % max;
  };
  const themes = Array.from({ length: themeCount }, (_, index) => ({
    id: index + 1,
    title: topics[index % topics.length]!,
    icon: null
  }));
  const concepts: Schemas["ConceptNode"][] = [];
  for (let index = 0; index < conceptCount; index++) {
    const theme_id = (index % themeCount) + 1;
    const own = concepts.filter(concept => concept.theme_id === theme_id);
    const others = concepts.filter(
      concept => concept.theme_id !== theme_id && concept.from_sources
    );
    const parents = new Set<number>();
    if (own.length && random(10)) {
      parents.add(own[Math.max(0, own.length - 1 - random(4))]!.id);
      if (random(4) === 0) parents.add(own[random(own.length)]!.id);
    }
    const prerequisites = new Set<number>();
    if (others.length && random(5) < 2) {
      prerequisites.add(others[random(others.length)]!.id);
      if (random(3) === 0) prerequisites.add(others[random(others.length)]!.id);
    }
    const required = [...parents, ...prerequisites];
    const ready = required.every(
      id => concepts.find(concept => concept.id === id)?.completed
    );
    const from_sources = random(12) > 0;
    const completed =
      ready && from_sources && index < conceptCount / 2 && random(5) > 0;
    concepts.push({
      id: index + 1,
      theme_id,
      title: `${parts[random(parts.length)]} ${index + 1}`,
      description: "A short description with $A x = b$.",
      icon: null,
      from_sources,
      parent_ids: [...parents],
      prerequisite_ids: [...prerequisites],
      exercises: from_sources ? 5 : 0,
      exercises_passed: completed ? 5 : ready && from_sources ? random(4) : 0,
      completed,
      content_state: from_sources ? "ready" : "none",
      lesson_pages: from_sources ? 5 : 0,
      new_information: false,
      correcting: false,
      correction_error: null
    });
  }
  return { themes, concepts, to_strengthen: [] };
}
