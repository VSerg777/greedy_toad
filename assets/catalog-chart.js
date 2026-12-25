function cloudMeasure(point){
 if(point.review)return 'Проверить фасовку';
 return point.perUnit?'за 1 '+unitName(point.unit):'за упаковку';
}
function packGroups(group){
 const packs=new Map();
 for(const item of group){
   const size=Number(item.size.toFixed(9));
   if(!packs.has(size))packs.set(size,[]);
   packs.get(size).push(item);
 }
 return packs;
}
function cloudSearchKey(text){
 return String(text).toLowerCase().replaceAll('ё','е').replace(/[^a-zа-я0-9]+/g,' ').trim();
}
function packComparisons(pair){
 const results=[];
 pair.points.forEach((product,productIndex)=>{
   const add=(groups,sizes,review)=>{
     const packs=sizes.map(n=>n?packLabel(n,product.unit):'?');
     const label=groups[0][0].title+' · '+(packs[0]===packs[1]?packs[0]:packs.join(' / '))+(product.plu?' · PLU '+product.plu:'');
     const terms=[product.plu,label,...groups.flat().map(o=>o.title)].join(' ');
     results.push({productIndex,groups,sizes,review,unit:product.unit,plu:product.plu,label,
                   key:[productIndex,...sizes].join(':'),text:cloudSearchKey(terms)});
   };
   if(product.unit==='pack'){
     add(product.offers,[null,null],true);
     return;
   }
   const [left,right]=product.offers.map(packGroups);
   for(const [a,first] of left){
     for(const [b,second] of right){
       add([first,second],[a,b],first.some(o=>o.estimated)||second.some(o=>o.estimated));
     }
   }
 });
 return results;
}
function chartPrice(point,perUnit,metric){
 const offers=point.groups.map(group=>group.map(o=>({...o,cost:perUnit?o.price/o.size:o.price})));
 const prices=offers.map(group=>cloudCost(group,metric));
 const [a,b]=prices.map(v=>Math.round(v*100));
 const side=point.review?null:a===b?2:a<b?0:1;
 return {...point,offers,prices,side,perUnit,gap:Math.abs(a-b)/100};
}
function chartEvidence(point,names,metric){
 const match=point.plu?'<b>PLU '+esc(point.plu)+'</b>':'Совпадение по названию';
 const measure=cloudMeasure(point);
 let verdict='';
 if(point.review){
   const reason=point.unit==='pack'?'Фасовка неизвестна или единицы различаются.':'Фасовка рассчитана приблизительно.';
   verdict='<p class="cloud-flag">'+reason+' Показаны цены из каталога. Товар исключён из итогов.</p>';
 }else if(point.side===2){
   verdict='<p class="cloud-saving">Цены совпадают · '+measure+'</p>';
 }else{
   verdict='<p class="cloud-saving">'+esc(shopName(names[point.side]))+' дешевле на '+fmt(point.gap)+' ₽ '+measure+'</p>';
 }
 const cards=point.offers.map((group,i)=>{
   const best=point.side===i;
   const amount=point.perUnit?' / '+unitName(point.unit):'';
   const entries=group.map(o=>{
     const pack=point.unit==='pack'?esc(o.listed||'не указана'):packLabel(o.size,point.unit);
     const rate=point.unit==='pack'?'':fmt(o.price/o.size)+' ₽ / '+unitName(point.unit);
     const quoted=o.quoted?'Указанная мера цены':'Фасовка';
     const prices=point.perUnit||point.review?fmt(o.price)+' ₽':rate;
     const mark=o.estimated?estimateMark:'';
     return `<small>${esc(o.title)}${mark}<br>${quoted}: ${pack}<br>${prices} · ${productLink(o,names[i])}</small>`;
   }).join('');
   return `<article class="${best?'cloud-deal':''}">${best?'<strong class="best-mark" aria-label="Лучшая цена">✓</strong>':''}${shopLabel(names[i])}<strong class="cloud-amount">${fmt(point.prices[i])} ₽${amount}</strong>${entries}</article>`;
 }).join('');
 return '<small>'+match+' · '+esc(strategies[metric].label)+'</small>'+verdict+'<div class="cloud-stores">'+cards+'</div>';
}

let cloudView=null;
function setupCloudZoom(svg,points,pricesMin,pricesMax,view){
 const minus=el('cloud-minus'), plus=el('cloud-plus'), fit=el('cloud-fit');
 const dots=Array.from(svg.querySelectorAll('circle'));
 const side=365, left=72, bottom=413, top=bottom-side;
 const range=pricesMax-pricesMin;
 const positions=points.map(p=>p.prices.map(value=>(Math.log10(value)-pricesMin)/range));
 const bound=(v,limit)=>Math.max(0,Math.min(v,limit));
 const visible=v=>v>=0 && v<=1;
 const screen=(value,offset)=>(value-offset)*view.zoom;
 let drag=null;

 function drawAxis(offset,vertical){
   const min=pricesMin+range*offset, max=min+range/view.zoom;
   const values=[];
   if(max-min>=1.2){
     for(let power=Math.floor(min);power<=Math.ceil(max);power++){
       for(const base of [1,2,5])values.push(base*10**power);
     }
   }else{
     // Use more frequent ticks when zoomed into one price decade.
     const spacing=(10**max-10**min)/6;
     const magnitude=10**Math.floor(Math.log10(spacing));
     const step=[1,2,5,10].find(n=>n*magnitude>=spacing)*magnitude;
     for(let n=Math.ceil(10**min/step);n*step<=10**max;n++)values.push(n*step);
   }
   let last=-Infinity, marks='';
   for(const v of values){
     const t=(Math.log10(v)-min)*view.zoom/range;
     if(!visible(t))continue;
     const pos=t*side;
     const label=Number(v.toPrecision(10)).toLocaleString('ru-RU',{maximumSignificantDigits:9});
     const space=vertical?21:Math.max(45,8*label.length+8);
     if(pos-last<space)continue;
     last=pos;
     marks+=vertical
       ?`<path d="M72 ${bottom-pos} H437" stroke="#d7ded6"/><text x="64" y="${bottom-pos+4}" text-anchor="end">${label}</text>`
       :`<path d="M${left+pos} 48 V413" stroke="#d7ded6"/><text x="${left+pos}" y="433" text-anchor="middle">${label}</text>`;
   }
   return marks;
 }
 function draw(){
   const z=view.zoom;
   const limit=1-1/z;
   view.x=bound(view.x,limit);
   view.y=bound(view.y,limit);
   const shift=(view.x-view.y)*side*z;
   const y1=bottom-shift, y2=top-shift;
   const background=el('cloud-background');
   background.children[0].setAttribute('d',`M72 48H437V${y2}L72 ${y1}Z`);
   background.children[1].setAttribute('d',`M72 413H437V${y2}L72 ${y1}Z`);
   background.children[2].setAttribute('d',`M72 ${y1}L437 ${y2}`);
   el('cloud-grid-lines').innerHTML=drawAxis(view.x,false)+drawAxis(view.y,true);
   dots.forEach((dot,i)=>{
     const x=screen(positions[i][0],view.x), y=screen(positions[i][1],view.y);
     dot.style.display=visible(x)&&visible(y)?'':'none';
     dot.setAttribute('cx',left+side*x);
     dot.setAttribute('cy',bottom-side*y);
   });
   svg.classList.toggle('zoomed',z>1);
   minus.disabled=fit.disabled=z===1;
   plus.disabled=z===16;
 }
 function zoom(factor){
   const next=Math.max(1,Math.min(16,view.zoom*factor));
   const selected=positions[Number(el('cloud-select').value)];
   const anchor=selected && visible(screen(selected[0],view.x)) && visible(screen(selected[1],view.y))
     ?selected:[view.x+.5/view.zoom,view.y+.5/view.zoom];
   view.zoom=next;
   view.x=anchor[0]-.5/view.zoom;
   view.y=anchor[1]-.5/view.zoom;
   draw();
 }
 minus.onclick=()=>zoom(.5);
 plus.onclick=()=>zoom(2);
 fit.onclick=()=>zoom(0);
 svg.onkeydown=event=>{
   const moves={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,1],ArrowDown:[0,-1]};
   if(event.ctrlKey||event.metaKey||event.altKey)return;
   if(event.key==='+'||event.key==='=')zoom(2);
   else if(event.key==='-')zoom(.5);
   else if(event.key==='0')zoom(0);
   else if(view.zoom>1 && moves[event.key]){
     const [dx,dy]=moves[event.key];
     view.x+=dx*.15/view.zoom;
     view.y+=dy*.15/view.zoom;
     draw();
   }else return;
   event.preventDefault();
 };
 svg.onpointerdown=event=>{
   if(view.zoom===1||event.button!==0||!event.isPrimary)return;
   const scale=svg.getScreenCTM().a*side*view.zoom;
   drag={id:event.pointerId,x:event.clientX,y:event.clientY,startX:view.x,startY:view.y,scale};
 };
 svg.onpointermove=event=>{
   if(!drag||event.pointerId!==drag.id)return;
   const dx=event.clientX-drag.x, dy=event.clientY-drag.y;
   if(!svg.hasPointerCapture(drag.id)){
     if(Math.hypot(dx,dy)<4)return;
     svg.setPointerCapture(drag.id);
   }
   view.x=drag.startX-dx/drag.scale;
   view.y=drag.startY+dy/drag.scale;
   draw();
 };
 svg.onpointerup=svg.onpointercancel=svg.onlostpointercapture=()=>{drag=null};
 draw();
 return index=>{
   const [x,y]=positions[index];
   if(visible(screen(x,view.x))&&visible(screen(y,view.y)))return;
   view.x=x-.5/view.zoom;
   view.y=y-.5/view.zoom;
   draw();
 };
}
let cloudSelection=null;
function catalogChart(metric){
 const select=el('cloud-select'), svg=el('cloud'), search=el('cloud-search');
 const size=el('cloud-size'), basis=el('cloud-price'), status=el('cloud-status');
 const pairIndex=el('cloud-pair').value;
 const pair=data.pairs[Number(pairIndex)];
 const review=status.value==='review';
 const perUnit=!review && basis.value==='unit';
 const identity=[pairIndex,metric,review,size.value,perUnit].join(':');
 if(!cloudView || cloudView.identity!==identity){
   cloudView={identity,zoom:1,x:0,y:0};
 }
 el('cloud-zoom').hidden=true;
 select.replaceChildren();
 svg.replaceChildren();
 svg.hidden=true;
 el('cloud-evidence').replaceChildren();
 el('cloud-guide').textContent='';
 el('cloud-count').textContent='Выбрать товар';
 select.disabled=true;
 status.disabled=search.disabled=pairIndex==='';
 size.disabled=basis.disabled=review||pairIndex==='';
 if(pairIndex===''){
   el('cloud-summary').textContent='Отметьте хотя бы два магазина для сравнения.';
   return;
 }
 const names=pair.shops;
 const colors=names.map(shop=>getComputedStyle(el('shop-'+shop).parentElement).getPropertyValue('--shop-color').trim());
 const comparisons=packComparisons(pair);
 const needs= comparisons.filter(p=>p.review).length;
 status.options[1].textContent='Проверить фасовку ('+needs+')';
 const points=comparisons.filter(p=>{
   if(review)return p.review;
   if(p.review)return false;
   return size.value==='all'||(size.value==='same')===(p.sizes[0]===p.sizes[1]);
 }).map(p=>chartPrice(p,perUnit,metric));
 const measure=review?'Цены из каталогов':perUnit?'Цена за 1 кг, 1 л или 1 шт.':'Цена за упаковку';
 const description=review?'Серые точки не участвуют в подсчёте победителей.':
   `Выше диагонали дешевле в магазине «${shopName(names[0])}», ниже — в магазине «${shopName(names[1])}».`;
 el('cloud-guide').textContent=measure+'. '+description+' Одна точка — одна пара фасовок. Обе шкалы логарифмические. После увеличения график можно перетаскивать.';
 const words=cloudSearchKey(search.value).split(' ').filter(Boolean);
 const matches=[];
 points.forEach((p,i)=>{
   p.hit=words.every(word=>p.text.includes(word));
   if(p.hit)matches.push(i);
 });
 const counts=[0,0,0], products=new Set();
 let byPlu=0;
 for(const i of matches){
   const point=points[i];
   products.add(point.productIndex);
   if(point.plu)byPlu++;
   if(!review)counts[point.side]++;
 }
 const tally=`<span>Товаров: <b>${products.size}</b> · пар фасовок: <b>${matches.length}</b></span>`;
 const source=`<span>По PLU: ${byPlu} · по названию: ${matches.length-byPlu}</span>`;
 const winners=names.map((name,i)=>`<span>${shopLabel(name)} дешевле: <b>${counts[i]}</b></span>`).join('');
 el('cloud-summary').innerHTML=tally+source+(review?'Цены для проверки, без выбора победителя.':winners+'<span>Поровну: <b>'+counts[2]+'</b></span>');
 el('cloud-count').textContent='Выбрать товар · '+matches.length+' из '+points.length;
 const empty=matches.length?'':words.length?'Совпадений нет. Измените запрос или выберите другую фасовку.':
   review?'У этой пары магазинов нет фасовок для проверки.':'Нет товаров с такой фасовкой. Выберите другую фасовку или пару магазинов.';
 if(!points.length){
   el('cloud-guide').textContent=empty;
   svg.onkeydown=svg.onpointerdown=svg.onpointermove=null;
   return;
 }
 select.disabled=!matches.length;
 select.replaceChildren(...matches.map(i=>new Option(points[i].label,String(i))));
 const logs=points.flatMap(p=>p.prices.map(v=>Math.log10(v)));
 const lo=Math.min(...logs)-.09, hi=Math.max(...logs)+.09;
 const dots=points.map((p,i)=>`<circle tabindex="${p.hit?0:-1}" data-i="${i}" class="${!p.hit?'dim':words.length?'hit':''}" r="${p.hit?5.8:4}" fill="${colors[p.side]||'#778179'}"><title>${esc(p.label)} · ${cloudMeasure(p)} · ${shopName(names[0])} ₽${fmt(p.prices[0])} / ${shopName(names[1])} ₽${fmt(p.prices[1])}</title></circle>`).join('');
 svg.innerHTML=`<title id="cloud-title">Сравнение цен: ${shopName(names[0])} и ${shopName(names[1])}</title><defs><clipPath id="cloud-clip"><rect x="72" y="48" width="365" height="365"/></clipPath></defs>
 <g clip-path="url(#cloud-clip)"><g id="cloud-background"><path fill="${colors[0]}" fill-opacity=".08"/><path fill="${colors[1]}" fill-opacity=".08"/><path stroke="#6b776f" stroke-dasharray="5 4"/></g></g>
 <g id="cloud-grid-lines" fill="#53665f" font-size="12"></g><text x="250" y="462" text-anchor="middle" fill="${colors[0]}">${shopName(names[0])} · ₽</text><text transform="translate(22 231) rotate(-90)" text-anchor="middle" fill="${colors[1]}">${shopName(names[1])} · ₽</text><g clip-path="url(#cloud-clip)">${dots}</g>`;

 svg.hidden=false;
 el('cloud-zoom').hidden=false;
 const reveal=setupCloudZoom(svg,points,lo,hi,cloudView);
 function inspect(index){
   const point=points[index];
   cloudSelection={pairIndex,key:point.key};
   select.value=String(index);
   svg.querySelector('.selected')?.classList.remove('selected');
   svg.querySelector('[data-i="'+index+'"]').classList.add('selected');
   el('cloud-evidence').innerHTML=chartEvidence(point,names,metric);
 }
 for(const dot of svg.querySelectorAll('circle')){
   const index=Number(dot.dataset.i);
   if(!points[index].hit){dot.style.pointerEvents='none';continue;}
   const show=()=>inspect(index);
   dot.onfocus=show;dot.onclick=show;dot.onpointerenter=show;
 }
 select.onchange=()=>{
   const index=Number(select.value);
   reveal(index);
   inspect(index);
 };
 if(!matches.length){
   el('cloud-evidence').textContent=empty;
   return;
 }
 const prior=matches.find(i=>cloudSelection?.pairIndex===pairIndex&&cloudSelection.key===points[i].key);
 const index=prior??matches[0];
 inspect(index);
 reveal(index);
}
for(const id of ['cloud-size','cloud-status','cloud-price','cloud-pair']){
 el(id).onchange=()=>catalogChart(el('metric').value);
}
el('cloud-search').oninput=()=>catalogChart(el('metric').value);
