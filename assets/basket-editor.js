// The generator embeds this script and the searchable catalog in the standalone HTML.
const basketStore = 'greedy-toad.baskets.v1';
const builtInNames = Object.keys(data.baskets);
const normalized = text => text.trim().toLocaleLowerCase('ru').replaceAll('ё','е').replace(/\s+/g,' ');
const aliases = new Map([
 ['свинина тушеная','Тушёнка'],['тушеная свинина','Тушёнка'],['говядина тушеная','Тушёнка'],['тушеная говядина','Тушёнка'],
 ['молоко 2,5%','Молоко'],['сливочное масло 82,5%','Сливочное масло'],
 ['лук','Репчатый лук'],['капуста','Белокочанная капуста'],['капуста белокочанная','Белокочанная капуста'],
 ['батон','Нарезной батон'],['молоко','Молоко'],['яйца','Куриные яйца С1'],['яйцо','Куриные яйца С1'],
 ['растительное масло','Подсолнечное масло'],['масло растительное','Подсолнечное масло'],['масло сливочное','Сливочное масло'],
 ['сливочное масло','Сливочное масло'],['томаты','Помидоры'],['куриное филе','Курица (филе)'],['курица филе','Курица (филе)'],
 ['фарш говяжий','Говяжий фарш'],['фарш куриный','Куриный фарш'],['фарш свиной','Свиной фарш'],['свинина','Свинина (охлаждённые отрубы)']
]);
const knownIngredients = new Map(data.lines.map(line=>[normalized(line.name),line.name]));
function ingredientName(text){
 const key=normalized(text);
 return knownIngredients.get(key) || aliases.get(key) || key;
}
const customBaskets=new Map();
try {
 const entries=JSON.parse(localStorage.getItem(basketStore) || '[]');
 for(const [name,items] of entries){
   if(typeof name==='string' && !builtInNames.includes(name) && Array.isArray(items) && items.length && items.every(i=>typeof i==='string' && i.trim())){
     customBaskets.set(name,items);
   }
 }
} catch { /* The built-in baskets also work when browser storage is unavailable. */ }

function searchIngredient(name){
 name=ingredientName(name);
 if(lineByName.has(name)) return lineByName.get(name);
 if(searchedLines.has(name)) return searchedLines.get(name);
 const words=text=>normalized(text).match(/[\p{L}\p{N}]+/gu)||[];
 const query=words(name), byUnit=new Map();
 for(const shop of shops){
   for(const [title,unit,size,listed_size,price,url,row,estimated,basis] of data.search_index[shop]){
     const tokens=words(title);
     if(!query.length || !query.every(word=>tokens.includes(word))) continue;
     if(!byUnit.has(unit)) byUnit.set(unit,[]);
     byUnit.get(unit).push({shop,line:name,title,row,url,unit,size,listed_size,price,rate:price/size,estimated:!!estimated,basis:basis||'по фасовке каталога'});
   }
 }
 // Never combine piece counts, volumes and weights. Prefer coverage, then number of offers.
 const coverage=group=>new Set(group.map(p=>p.shop)).size;
 const offers=[...byUnit.values()].sort((a,b)=>coverage(b)-coverage(a)||b.length-a.length)[0]||[];
 const unit=offers[0]?.unit;
 const sizes=shops.map(s=>offers.filter(p=>p.shop===s)).filter(g=>g.length).map(g=>Math.min(...g.map(p=>p.size)));
 const qty=!unit?null:(unit==='piece'||unit==='bag')?1:[.1,.2,.5,.75,1].find(step=>step>=Math.max(...sizes))||1;
 const stats={};
 for(const shop of shops){
   const group=offers.filter(p=>p.shop===shop);
   if(group.length) stats[shop]={n:group.length,...Object.fromEntries(Object.keys(strategies).map(key=>[key,cloudCost(group.map(p=>({cost:p.rate})),key)]))};
 }
 const unavailable=shops.filter(shop=>!stats[shop] && (data.audit_details[shop]['Нет в наличии']||[]).some(product=>{
   const tokens=words(product.title);
   return query.length && query.every(word=>tokens.includes(word));
 }));
 const line={unavailable,name,group:'Поиск по названию',qty,unit:unit||'kg',stats,step:qty};
 searchedLines.set(name,line);
 data.products.push(...offers);
 return line;
}
function refreshBasketMenu(selected){
 el('basket').replaceChildren(...[...builtInNames,...customBaskets.keys()].map(name=>new Option(name,name)));
 el('basket').value=selected;
}
function persistBaskets(next){
 try {localStorage.setItem(basketStore,JSON.stringify([...next]));return true;}
 catch {return false;}
}
const editor=el('basket-editor'), chips=el('chosen-items'), message=el('editor-status');
const input=el('ingredient-input'), titleInput=el('basket-name');
let draft=[];
function showChips(){
 chips.replaceChildren(...draft.map((name,i)=>{
   const chip=document.createElement('span'),remove=document.createElement('button');
   chip.className='ingredient-chip';chip.append(name);
   remove.type='button';remove.textContent='×';remove.setAttribute('aria-label','Удалить '+name);
   remove.onclick=()=>{draft.splice(i,1);showChips();};
   chip.append(remove);return chip;
 }));
}
function addIngredients(){
 const duplicates=[];
 // A comma between digits belongs to a product name such as «Молоко 2,5%».
 for(const value of input.value.split(/,(?!\d)|(?<!\d),(?=\d)/).map(s=>s.trim()).filter(Boolean)){
   const name=ingredientName(value);
   if(draft.includes(name)) duplicates.push(name);else draft.push(name);
 }
 message.textContent=duplicates.length?'Уже в списке: '+duplicates.join(', '):'';
 input.value='';showChips();input.focus();
}
el('create-basket').onclick=()=>{
 draft=[];showChips();titleInput.value='';input.value='';message.textContent='';
 editor.showModal();titleInput.focus();
};
el('add-item').onclick=addIngredients;
input.onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();addIngredients();}};
el('cancel-basket').onclick=()=>editor.close();
el('basket-form').onsubmit=event=>{
 event.preventDefault();
 if(input.value.trim()) addIngredients();
 const name=titleInput.value.trim();
 if(!name || !draft.length){message.textContent='Введите название и добавьте хотя бы один ингредиент.';return;}
 if([...builtInNames,...customBaskets.keys(),smartBasket.name].some(n=>normalized(n)===normalized(name))){
   message.textContent='Корзина с таким названием уже существует.';return;
 }
 const next=new Map(customBaskets).set(name,[...draft]);
 if(!persistBaskets(next)){message.textContent='Браузер не разрешил сохранить корзину.';return;}
 customBaskets.set(name,[...draft]);refreshBasketMenu(name);editor.close();selectBasket();
};
el('delete-basket').onclick=()=>{
 const name=el('basket').value;
 if(!customBaskets.has(name))return;
 const next=new Map(customBaskets);next.delete(name);
 if(!persistBaskets(next)){el('basket-status').textContent='Браузер не разрешил удалить корзину.';return;}
 customBaskets.delete(name);excludedIngredients.delete(name);refreshBasketMenu('Default');selectBasket();
};
refreshBasketMenu('Борщ по Минсельхозовски');
