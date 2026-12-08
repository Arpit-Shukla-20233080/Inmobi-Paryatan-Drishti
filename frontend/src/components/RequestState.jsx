import {LoadingState} from "./ui";

export function RequestState({query,missing="Record unavailable"}) {
  if(query.isError) {
    const error=query.error;
    const label=error.routeMissing?"This feature is unavailable on this server":error.status===404?missing:
      error.status===403?"Operator access required":error.status===409?"Stored record changed":null;
    return <p role="alert">{[label,error.message,error.code].filter(Boolean).join(" · ")}</p>;
  }
  if(query.isPending)return <LoadingState label="Loading records"/>;
  return null;
}
