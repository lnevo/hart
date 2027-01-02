// Every chart has the same pointer and keyboard reader.
function bindReader(graph){
 const series=graph.dataset.readings.split('|')
 let index=series.length-1
 graph.setAttribute('role','slider')
 graph.setAttribute('aria-valuemin','0')
 graph.setAttribute('aria-valuemax',series.length-1)
 function inspect(i){
   index=Math.max(0,Math.min(series.length-1,i))
   graph.parentNode.querySelector('output').textContent=series[index]
   graph.setAttribute('aria-valuenow',index)
   graph.setAttribute('aria-valuetext',series[index])
   graph.style.setProperty('--cursor',(2+index*96/(series.length-1))+'%')
 }
 inspect(index)
 graph.onpointerdown=graph.onpointermove=e=>{
   const bounds=graph.getBoundingClientRect()
   inspect(Math.round(((e.clientX-bounds.left)/bounds.width-.02)/.96*(series.length-1)))
 }
 graph.onkeydown=e=>{
   const keys={Home:0,End:series.length-1,ArrowLeft:index-1,ArrowRight:index+1}
   if(Object.hasOwn(keys,e.key)){e.preventDefault();inspect(keys[e.key])}
 }
}
window.hartBindReader=bindReader
for(const graph of document.querySelectorAll('[data-readings]')) bindReader(graph)
