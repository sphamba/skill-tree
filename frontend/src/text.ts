const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();

/** Compares without accents and without upper case. */
export const matches = (text: string, search: string) =>
  plain(text).includes(plain(search.trim()));

export const plural = (count: number, noun: string) =>
  `${count} ${noun}${count === 1 ? "" : "s"}`;
