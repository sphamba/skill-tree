import { flushPromises } from "@vue/test-utils";
import { expect, test } from "vitest";

import { ApiError } from "@/api/client";
import { useLoad } from "@/composables/load";

function setUp() {
  const answers: ((value: string) => void)[] = [];
  const state = useLoad(
    () => new Promise<string>(resolve => answers.push(resolve))
  );
  return { ...state, answers };
}

test("the latest call wins", async () => {
  const { data, load, answers } = setUp();
  void load();
  void load();
  answers[1]!("new");
  answers[0]!("old");
  await flushPromises();
  expect(data.value).toBe("new");
});

test("a refresh waits for the call that runs", async () => {
  const { data, load, refresh, answers } = setUp();
  void load();
  void refresh();
  expect(answers).toHaveLength(1);
  answers[0]!("first");
  await flushPromises();
  expect(data.value).toBe("first");
  void refresh();
  answers[1]!("second");
  await flushPromises();
  expect(data.value).toBe("second");
});

test("the data goes away only if the item does not exist now", async () => {
  let reason = new ApiError("The server has a problem.", 500);
  const { data, error, load } = useLoad<string>(() => Promise.reject(reason));
  data.value = "old";
  await load();
  expect([data.value, error.value]).toEqual(["old", reason.message]);
  reason = new ApiError("This subject does not exist.", 404);
  await load();
  expect([data.value, error.value]).toEqual([undefined, reason.message]);
});
