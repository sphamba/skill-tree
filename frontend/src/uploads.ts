import { connectionError, responseError } from "@/api/client";

export const ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp";
export const MAX_FILE_SIZE = 100 * 1024 * 1024;

const WRONG_TYPE =
  "The file is not a PDF, PNG, JPEG or WebP file. Save it as a PDF, then add it again.";
const TOO_LARGE =
  "The file is larger than 100 MiB. Divide it into smaller files, then add them.";

/** The message for a file that the uploader refuses before the upload. */
export function rejectionText(failedPropValidation: string): string {
  switch (failedPropValidation) {
    case "accept":
      return WRONG_TYPE;
    case "max-file-size":
      return TOO_LARGE;
    default:
      return "You added this file already.";
  }
}

/** The message for an upload that failed. The status is 0 if there is no connection. */
export function failureText(status: number, body: string): string {
  if (status === 0) return connectionError().message;
  if (status === 413) return TOO_LARGE;
  if (status === 415) return WRONG_TYPE;
  return responseError(status, body).message;
}
