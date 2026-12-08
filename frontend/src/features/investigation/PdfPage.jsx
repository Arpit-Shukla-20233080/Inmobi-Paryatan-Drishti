import {useEffect,useRef,useState} from "react";
import {AnnotationMode,GlobalWorkerOptions,getDocument} from "pdfjs-dist";
import worker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import {documentBlob} from "../../services/api";
import {Button,LoadingState} from "../../components/ui";

GlobalWorkerOptions.workerSrc=worker;
const assets=new URL(import.meta.env.BASE_URL+"pdf-assets/",window.location.origin).href;

export function validPage(page,total) {
  return Number.isInteger(page)&&page>=1&&page<=total;
}

export function loadOriginalPdf(id,{fetchDocument=documentBlob,openDocument=getDocument}={}) {
  const controller=new AbortController();
  let loadingTask;
  const started=performance.now();
  const promise=fetchDocument(id,controller.signal).then(async blob=>{
    const fetchMs=performance.now()-started;
    if(blob.type.split(";")[0]!=="application/pdf") throw new Error("Unsupported document type.");
    const data=new Uint8Array(await blob.arrayBuffer());
    if(controller.signal.aborted) throw new DOMException("Load cancelled","AbortError");
    const parseStart=performance.now();
    loadingTask=openDocument({data,isEvalSupported:false,enableXfa:false,stopAtErrors:true,
      standardFontDataUrl:assets+"standard_fonts/",cMapUrl:assets+"cmaps/",cMapPacked:true,
      wasmUrl:assets+"wasm/",iccUrl:assets+"iccs/",maxImageSize:16000000});
    const document=await loadingTask.promise;
    return {document,fetchMs,parseMs:performance.now()-parseStart};
  });
  return {promise,dispose(){
    controller.abort();
    if(loadingTask) void loadingTask.destroy().catch(()=>{});
  }};
}

export default function PdfPage({documentId,citedPage,fetchDocument=documentBlob,label="Original PDF"}) {
  const [result,setResult]=useState(null),[fileError,setFileError]=useState(null),[attempt,retry]=useState(0);
  const [page,setPage]=useState(citedPage),[zoom,setZoom]=useState(null),[width,setWidth]=useState(0),[rendered,setRendered]=useState(null);
  const region=useRef(null),surface=useRef(null);
  const pdf=result?.document;
  const ready=pdf&&validPage(page,pdf.numPages);

  useEffect(()=>{
    let current=true;
    const load=loadOriginalPdf(documentId,{fetchDocument});
    load.promise.then(value=>{if(current)setResult(value);},error=>{if(current)setFileError(error);});
    return ()=>{current=false;load.dispose();};
  },[documentId,attempt,fetchDocument]);

  useEffect(()=>{
    const viewport=region.current;
    if(!viewport) return;
    const resize=new ResizeObserver(([entry])=>setWidth(Math.max(0,Math.floor(entry.contentRect.width))));
    resize.observe(viewport);
    return ()=>resize.disconnect();
  },[]);

  useEffect(()=>{
    if(!ready||!width) return;
    const target=surface.current;
    let capture,renderTask,cancelled=false;
    const key=JSON.stringify([page,zoom,width]);
    const start=performance.now();
    async function render() {
      const pdfPage=await pdf.getPage(page);
      if(cancelled) return;
      const base=pdfPage.getViewport({scale:1});
      const fitWidth=Math.min(width/base.width,1.6);
      const scale=zoom==="page"?Math.min(fitWidth,640/base.height):zoom??fitWidth;
      const viewport=pdfPage.getViewport({scale});
      const density=Math.min(window.devicePixelRatio||1,2,Math.sqrt(8000000/(viewport.width*viewport.height)));
      capture=document.createElement("canvas");
      capture.width=Math.max(1,Math.floor(viewport.width*density));
      capture.height=Math.max(1,Math.floor(viewport.height*density));
      capture.style.width=Math.floor(viewport.width)+"px";
      capture.style.height=Math.floor(viewport.height)+"px";
      capture.setAttribute("role","img");
      capture.setAttribute("aria-label",label+" page "+page);
      capture.dataset.page=String(page);
      renderTask=pdfPage.render({canvas:capture,viewport,transform:[density,0,0,density,0,0],annotationMode:AnnotationMode.DISABLE});
      await renderTask.promise;
      if(cancelled) return;
      target.replaceChildren(capture);
      setRendered({key,ms:performance.now()-start,scale});
    }
    render().catch(()=>{if(!cancelled)setRendered({key,error:true});});
    return ()=>{
      cancelled=true;
      renderTask?.cancel();
      // Keep the displayed page until the next render can replace it atomically.
      if(capture && !capture.isConnected) {capture.width=0;capture.height=0;}
    };
  },[pdf,ready,page,zoom,width,label]);

  const status=rendered?.key===JSON.stringify([page,zoom,width])?rendered:null;
  function adjust(delta) {
    setZoom(Math.max(0.25,Math.min(3,(status?.scale||1)+delta)));
  }
  return <section className="pdf-viewer" aria-label={label+" viewer"} data-fetch-ms={result?.fetchMs} data-parse-ms={result?.parseMs}
    data-render-ms={status?.ms}>
    <div className="pdf-toolbar">
      <Button aria-label="Previous page" disabled={!ready||page<=1} onClick={()=>setPage(page-1)}>Previous</Button>
      <span aria-live="polite">Page {page} of {pdf?.numPages??"—"}</span>
      <Button aria-label="Next page" disabled={!ready||page>=pdf?.numPages} onClick={()=>setPage(page+1)}>Next</Button>
      <Button disabled={!ready} onClick={()=>adjust(-0.2)}>Zoom out</Button>
      <Button disabled={!ready} onClick={()=>adjust(0.2)}>Zoom in</Button>
      <Button aria-pressed={zoom===null} disabled={!ready} onClick={()=>setZoom(null)}>Fit width</Button>
      <Button aria-pressed={zoom==="page"} disabled={!ready} onClick={()=>setZoom("page")}>Fit page</Button>
      <Button disabled={!ready} onClick={()=>setZoom(1)}>Reset zoom</Button>
    </div>
    {fileError?<p className="pdf-feedback" role="alert">Original PDF unavailable or unreadable. <Button onClick={()=>{setResult(null);setFileError(null);retry(attempt+1);}}>Try again</Button></p>:
      !pdf?<LoadingState label="Loading original PDF"/>:!ready?<p className="pdf-feedback" role="alert">The cited page is outside this original document.</p>:
      status?.error?<p className="pdf-feedback" role="alert">This original page could not be rendered.</p>:
      !rendered && !status?<LoadingState label={"Rendering original PDF page "+page}/>:null}
    <div className="pdf-scroll" ref={region} aria-label="Scrollable original document" tabIndex={0}>
      <div ref={surface} className="pdf-sheet"/>
    </div>
    {ready&&page!==citedPage&&<p className="pdf-feedback">The verified citation belongs to page {citedPage}.
      <Button onClick={()=>setPage(citedPage)}>Return to cited page</Button></p>}
  </section>;
}

