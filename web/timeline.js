async function showTimeline() {
 const panel=document.querySelector("#timeline"), response=await fetch("/api/timeline");
 if(!response.ok) throw Error("Не удалось загрузить шкалу");
 const data=await response.json();
 if(page!=="schedule")return;
 panel.replaceChildren();
 if(!data.operations.length)return;
 const add=(parent,tag,text,cls)=>{const el=document.createElement(tag);if(text!=null)el.textContent=text;if(cls)el.className=cls;parent.append(el);return el};
 add(panel,"h2","Временная шкала");
 add(panel,"p",`Штраф: ${data.penalty}   ·   Просрочено заказов: ${data.late}   ·   Окончание: ${data.finish.replace("T"," ")}`);
 const loads=add(panel,"div",null,"loads");
 for(const r of data.resources)add(loads,"span",r.name+" · "+r.load+"%");
 const controls=add(panel,"div",null,"zoom"), viewport=add(panel,"div",null,"timeview");
 let scale=2;
 const stamp=s=>Date.parse(s+"Z")/60000;
 const first=Math.floor(Math.min(...data.operations.map(r=>stamp(r.start_at)))/60)*60;
 const last=Math.max(...data.operations.map(r=>stamp(r.end_at)));
 const tooltip=add(panel,"div",null,"timehint");tooltip.hidden=true;
 function render(){
  viewport.replaceChildren();tooltip.hidden=true;
  const canvas=add(viewport,"div",null,"timecanvas");canvas.style.width=(160+(last-first+60)*scale)+"px";
  const axis=add(canvas,"div",null,"axis");add(axis,"strong","Ресурс");
  const tick=Math.max(60,Math.ceil(115/scale/60)*60);
  for(let m=first;m<=last;m+=tick){const t=add(axis,"small",new Date(m*60000).toISOString().slice(5,16).replace("T"," "));t.style.left=(160+(m-first)*scale)+"px"}
  for(const res of data.resources){
   const lane=add(canvas,"div",null,"lane");add(lane,"strong",res.name);
   for(const r of data.operations.filter(o=>o.worker_id===res.id||o.machine_id===res.id)){
    const label="#"+r.order_id+" "+r.operation,b=add(lane,"button",label,"block"+(r.overdue?" overdue":""));
    b.style.left=(160+(stamp(r.start_at)-first)*scale)+"px";b.style.width=Math.max(2,(stamp(r.end_at)-stamp(r.start_at))*scale-1)+"px";
    b.onmouseenter=b.onfocus=()=>{tooltip.textContent=`${label} | Сотрудник: ${r.worker} | Станок: ${r.machine||"—"} | ${r.start_at.replace("T"," ")} — ${r.end_at.replace("T"," ")}`;tooltip.hidden=false};
    b.onmouseleave=b.onblur=()=>tooltip.hidden=true;
   }
  }
 }
 function zoom(mult,anchor=viewport.clientWidth/2){const old=scale,pos=viewport.scrollLeft;scale=Math.min(24,Math.max(.15,scale*mult));render();viewport.scrollLeft=(pos+anchor-160)*scale/old-anchor+160}
 for(const [text,fn] of [["−",()=>zoom(0.65)],["+",()=>zoom(1.6)],["Всё расписание",()=>{scale=(viewport.clientWidth-166)/(last-first+60);render();viewport.scrollLeft=0}]]){
  add(controls,"button",text).onclick=fn;
 }
 add(controls,"span","Колесо — масштаб · полоса прокрутки — перемещение · оранжевый — просрочка");
 viewport.onwheel=e=>{if(e.shiftKey)return;e.preventDefault();zoom(e.deltaY<0?1.25:.8,e.clientX-viewport.getBoundingClientRect().left) };
 render();
}
