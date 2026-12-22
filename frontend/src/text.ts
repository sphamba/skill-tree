const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();

/** Compares without accents and without upper case. */
export const matches = (text: string, search: string) =>
  plain(text).includes(plain(search.trim()));
