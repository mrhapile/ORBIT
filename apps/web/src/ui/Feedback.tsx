import { AlertCircle, LoaderCircle } from "lucide-react";

export function Loading({ label }: { label: string }) {
  return (
    <div className="loading" role="status">
      <LoaderCircle size={19} className="spin" aria-hidden="true" />
      {label}
    </div>
  );
}

export function ErrorNotice({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="error-notice" role="alert">
      <AlertCircle size={19} aria-hidden="true" />
      <div>
        <p>{message}</p>
        {retry && (
          <button className="text-button" type="button" onClick={retry}>
            Try again
          </button>
        )}
      </div>
    </div>
  );
}
