/* The pop-out window (?board=pop) shows only the board: marked on <html> before the first paint. */
if(/[?&]board=pop\b/.test(location.search))document.documentElement.classList.add("board-pop")
