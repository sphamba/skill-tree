import { Loading, Notify, useQuasar } from "quasar";
import { useRouter } from "vue-router";

import { api, notifyError, type Schemas } from "@/api/client";
import SubjectDialog from "@/components/SubjectDialog.vue";
import { useLibraryStore } from "@/stores/library";

type Subject = Schemas["SubjectProgress"];

/** The dialogs that change and delete a subject. */
export function useSubjectActions() {
  const $q = useQuasar();
  const router = useRouter();
  const library = useLibraryStore();

  const edit = (subject: Subject) =>
    $q
      .dialog({ component: SubjectDialog, componentProps: { subject } })
      .onOk(library.load);

  const remove = ({ id, title }: Subject) =>
    $q
      .dialog({
        title: `Delete “${title}”?`,
        message:
          "This deletes all its themes, concepts, lessons and exercises, and your progress. Work that runs for this subject stops. You cannot undo it. The documents stay in your library.",
        focus: "cancel",
        ok: {
          label: "Delete the subject",
          color: "negative",
          textColor: "on-primary"
        },
        cancel: { label: "Cancel", outline: true, color: "primary" }
      })
      .onOk(async () => {
        Loading.show({ message: "Deleting the subject" });
        try {
          await api("delete", "/api/subjects/{subject_id}", {
            path: { subject_id: id }
          });
          await router.replace({ name: "study" });
          Notify.create(`“${title}” is deleted.`);
        } catch (error) {
          notifyError(error);
        }
        await library.load();
        Loading.hide();
      });

  return { edit, remove };
}
