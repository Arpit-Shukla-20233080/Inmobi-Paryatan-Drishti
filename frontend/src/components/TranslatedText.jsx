import {useQuery} from "@tanstack/react-query";
import {useReview} from "../context";
import {officerRequest} from "../services/api";

function preservedTokens(text) {
  const tokens=text.match(/₹\s?[\d,]+(?:\.\d+)?(?:\s(?:crore|lakh|cr)\b)?|[A-Za-z]+(?:-[A-Za-z\d]+)+|\d{4}-\d{2}-\d{2}|\d+(?:[.,]\d+)*%?/g)??[];
  return JSON.stringify(tokens.sort());
}
export function TranslatedText({text}) {
  const language=useReview()?.language??"en";
  const query=useQuery({queryKey:["api","/translate/view",{text,language}],enabled:!!text&&language!=="en",staleTime:Infinity,
    queryFn:({signal})=>officerRequest("/translate/view",{body:{text,target_language:language},signal})});
  if(!text)return null;
  const d=query.data?.data;
  const released=d?.target_language===language&&d.translation_available===true&&d.numbers_preserved===true&&typeof d.translated_text==="string"&&!!d.translated_text.trim()&&preservedTokens(text)===preservedTokens(d.translated_text);
  return <div><p className="preserve-text">{released?d.translated_text:text}</p>{language!=="en"&&(!released?
    <small>{query.isPending?"Translating…":"Original shown · verified translation unavailable"}</small>:<details><summary>Original text</summary><p className="preserve-text">{text}</p></details>)}</div>;
}
