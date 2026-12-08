import {memo,useCallback,useEffect,useMemo,useRef,useState} from "react";
import {GeoJSON,MapContainer,Marker,Tooltip,useMap} from "react-leaflet";
import L from "leaflet";
import {Crosshair,Minus,Plus} from "lucide-react";
import "leaflet/dist/leaflet.css";
import {categories,districtName} from "./mapModel";
import {IconButton} from "./ui";

function Controls({state,districts,selected,onReset}) {
  const map=useMap();
  const bounds=useMemo(()=>L.geoJSON(state).getBounds(),[state]);
  const district=useMemo(()=>districts.features.find(feature=>districtName(feature)===selected),[districts,selected]);
  useEffect(()=>{
    const extent=district?L.geoJSON(district).getBounds():bounds;
    const fit=animate=>map.fitBounds(extent,{padding:district?[35,35]:[25,28],maxZoom:district?8:8,animate});
    const observer=new ResizeObserver(()=>{map.invalidateSize({pan:false});fit(false);});
    observer.observe(map.getContainer());
    if(!district) map.closePopup();
    fit(!!district&&!window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    return ()=>observer.disconnect();
  },[map,bounds,district]);
  function reset() {
    onReset();
    map.closePopup();
    map.fitBounds(bounds,{padding:[24,24],animate:false});
  }
  return <div className="map-controls" aria-label="Map controls">
    <IconButton label="Zoom in" onClick={()=>map.zoomIn(1,{animate:false})}><Plus size={18}/></IconButton>
    <IconButton label="Zoom out" onClick={()=>map.zoomOut(1,{animate:false})}><Minus size={18}/></IconButton>
    <IconButton label="Reset map view" onClick={reset}><Crosshair size={17}/></IconButton>
  </div>;
}

function GroupMarker({group,selected,project,onSelect}) {
  const [marker,setMarker]=useState(null);
  const icon=useMemo(()=>L.divIcon({className:"marker-host",html:"<span>"+group.items.length+"</span>",
    iconSize:[26,26],iconAnchor:[13,13]}),[group.items.length]);
  const description=[group.id,group.items.length+" projects",...Object.entries(group.counts).map(([key,value])=>(categories.find(([kind])=>kind===key)?.[1]||key)+" "+value)].join(" · ");
  useEffect(()=>{
    const element=marker?.getElement();
    if(!element) return;
    element.dataset.tone=group.tone;
    element.dataset.selected=String(selected);
    element.dataset.project=String(group.items.some(item=>item.project_id===project));
    element.setAttribute("aria-label","Select "+group.id+" district");
    element.setAttribute("aria-description",description);
    const focus=()=>marker.openTooltip(),blur=()=>marker.closeTooltip();
    element.addEventListener("focus",focus);element.addEventListener("blur",blur);
    return ()=>{element.removeEventListener("focus",focus);element.removeEventListener("blur",blur);};
  },[marker,icon,group,selected,project,description]);
  return <Marker ref={setMarker} position={[group.latitude,group.longitude]} icon={icon} title={group.id}
    eventHandlers={{click:()=>onSelect(group.id)}}><Tooltip>{description}</Tooltip></Marker>;
}

function DistrictNames({placements,groups}) {
  const map=useMap();
  const names=useMemo(()=>new Set(groups.map(group=>group.id)),[groups]);
  useEffect(()=>{
    const labels=L.layerGroup().addTo(map);
    function place() {
      labels.clearLayers();
      const occupied=groups.map(group=>{
        const point=map.latLngToContainerPoint([group.latitude,group.longitude]);
        return {left:point.x-13,right:point.x+13,top:point.y-13,bottom:point.y+13};
      });
      const anchors=Object.entries(placements||{}).sort(([a],[b])=>Number(names.has(b))-Number(names.has(a))||a.localeCompare(b));
      for(const [name,anchor] of anchors) {
        if(!names.has(name)&&map.getZoom()<7) continue;
        const location=[anchor.latitude,anchor.longitude];
        const point=map.latLngToContainerPoint(location), width=name.length*7+6;
        const offsets=names.has(name)?[[0,17],[0,-31],[width/2+15,-7],[-width/2-15,-7]]:[[0,0]];
        for(const [dx,dy] of offsets){
          const left=point.x+dx-width/2,top=point.y+dy,right=left+width,bottom=top+15,size=map.getSize();
          if(left<2||right>size.x-2||top<2||bottom>size.y-2||occupied.some(b=>left<b.right&&right>b.left&&top<b.bottom&&bottom>b.top))continue;
          const text=document.createElement("span");
          text.textContent=name;
          L.marker(location,{interactive:false,keyboard:false,zIndexOffset:500,icon:L.divIcon({className:"atlas-name",html:text,iconSize:[width,16],iconAnchor:[width/2-dx,-dy]})}).addTo(labels);
          occupied.push({left:left-2,right:right+2,top,bottom});break;
        }
      }
    }
    place();map.on("moveend zoomend resize",place);
    return ()=>{map.off("moveend zoomend resize",place);labels.remove();};
  },[map,placements,names,groups]);
  return null;
}
const Boundaries=memo(function Boundaries({districts,selected,onSelect,groups,ready}) {
  const latest=useRef({onSelect,groups,ready});
  useEffect(()=>{latest.current={onSelect,groups,ready};},[onSelect,groups,ready]);
  const events=useMemo(()=>({click:event=>{if(event.layer?.feature)latest.current.onSelect(districtName(event.layer.feature));}}),[]);
  const style=useCallback(feature=>({className:"district-shape",color:districtName(feature)===selected?"var(--primary)":"var(--district-line)",fillColor:districtName(feature)===selected?"var(--district-selected)":"var(--district-fill)",weight:0.85,fillOpacity:1}),[selected]);
  return <GeoJSON data={districts} style={style} onEachFeature={(feature,layer)=>{
    layer.bindTooltip(()=>{
      const name=districtName(feature), info=latest.current.groups.find(group=>group.id===name);
      const label=document.createElement("span");
      label.textContent=name+" · "+(latest.current.ready?(info?.items.length??0)+" applicable projects":"Coverage unavailable");
      return label;
    },{sticky:true});
  }} eventHandlers={events}/>;
});

export default function ProjectMap({state,districts,placements,groups,ready,selected,project,onSelect,onReset}) {
  return <div className="map-scene" aria-label="Offline Uttar Pradesh project map">
    <MapContainer center={[27,80.7]} zoom={6} minZoom={4} maxZoom={12} zoomSnap={0.25} zoomControl={false}
      attributionControl={false} scrollWheelZoom="center" zoomAnimation={!window.matchMedia("(prefers-reduced-motion: reduce)").matches} fadeAnimation={false}>
      <GeoJSON data={state} interactive={false} style={{className:"state-outline",color:"var(--state-line)",weight:3,fillOpacity:0}}/>
      <Boundaries districts={districts} selected={selected} onSelect={onSelect} groups={groups} ready={ready}/>
      <DistrictNames placements={placements} groups={groups}/>
      {groups.map(group=><GroupMarker key={group.id} group={group} selected={group.id===selected}
        project={project} onSelect={onSelect}/>)}
      <Controls state={state} districts={districts} selected={selected} onReset={onReset}/>
    </MapContainer><span className="attribution">Boundary data © geoBoundaries · DataMeet India · Pathways Data</span>
  </div>;
}
