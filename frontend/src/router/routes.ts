import type { RouteLocationNormalized, RouteRecordRaw } from "vue-router";

/** Gives the path parameters to the page as numbers. */
const props = ({ params }: RouteLocationNormalized) =>
  Object.fromEntries(
    Object.entries(params).map(([name, value]) => [
      name,
      value ? Number(value) : undefined
    ])
  );

/**
 * A page starts again when this key changes. It contains the required parameters. An
 * optional parameter and the query are a place in the same page.
 */
export const pageKey = ({ matched, params }: RouteLocationNormalized) =>
  matched[0]?.path.replace(/:(\w+)\(\\d\+\)(\??)/g, (_, name, optional) =>
    optional ? "" : `${params[name]}`
  );

const routes: RouteRecordRaw[] = [
  { path: "/", redirect: { name: "study" } },
  {
    name: "study",
    path: "/subjects/:subjectId(\\d+)?",
    component: () => import("@/pages/StudyPage.vue"),
    props
  },
  {
    name: "new-subject",
    path: "/subjects/new",
    component: () => import("@/pages/NewSubjectPage.vue")
  },
  {
    name: "library",
    path: "/references",
    component: () => import("@/pages/ReferencesPage.vue")
  },
  {
    name: "references",
    path: "/subjects/:subjectId(\\d+)/references",
    component: () => import("@/pages/ReferencesPage.vue"),
    props
  },
  {
    name: "tree",
    path: "/subjects/:subjectId(\\d+)/tree/:conceptId(\\d+)?",
    component: () => import("@/pages/TreePage.vue"),
    props
  },
  {
    name: "lesson",
    path: "/subjects/:subjectId(\\d+)/concepts/:conceptId(\\d+)/lesson/:page(\\d+)?",
    component: () => import("@/pages/LessonPage.vue"),
    props
  },
  {
    name: "exercises",
    path: "/subjects/:subjectId(\\d+)/concepts/:conceptId(\\d+)/exercises",
    component: () => import("@/pages/ExercisesPage.vue"),
    props
  },
  {
    name: "strengthen",
    path: "/subjects/:subjectId(\\d+)/concepts/:conceptId(\\d+)/strengthen",
    component: () => import("@/pages/ExercisesPage.vue"),
    props: route => ({ ...props(route), strengthen: true })
  },
  {
    name: "ingestion",
    path: "/subjects/:subjectId(\\d+)/ingestions/:ingestionId(\\d+)",
    component: () => import("@/pages/IngestionPage.vue"),
    props
  },
  {
    path: "/:path(.*)",
    component: () => import("@/pages/NotFoundPage.vue")
  }
];

export default routes;
