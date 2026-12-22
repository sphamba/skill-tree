import { flushPromises } from "@vue/test-utils";
import { expect, test } from "vitest";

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
