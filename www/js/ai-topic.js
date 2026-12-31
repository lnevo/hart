// Mount the site chrome for the page ID on <body data-page>.
document.addEventListener("DOMContentLoaded", function () {
  var id = document.body.getAttribute("data-page") || "behind";
  HARTOps.mountChrome(id).catch(function (err) {
    console.error(err);
  });
});
