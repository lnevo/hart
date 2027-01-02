// The bell's Expand dialog closed: repaint, as a pick or note may have been sent inside it.
document.addEventListener("hq-expand-close",function(){if(typeof hartRefresh==="function")hartRefresh()})
