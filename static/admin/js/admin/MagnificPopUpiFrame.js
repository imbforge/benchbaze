$(document).ready(function () {
  const magnificPopupLinks = [...document.querySelectorAll("a[class]")].filter(
    (link) =>
      [...link.classList].some((className) =>
        className.startsWith("magnific-popup-iframe")
      )
  );

  magnificPopupLinks.forEach((link) => {
    const href = link.getAttribute("href");
    if (!href) return;

    const [pathAndQuery, hash = ""] = href.split("#", 2);
    const [path, query = ""] = pathAndQuery.split("?", 2);
    const params = new URLSearchParams(query);

    params.set("_to_field", "id");
    params.set("_popup", "1");

    link.setAttribute(
      "href",
      `${path}?${params.toString()}${hash ? `#${hash}` : ""}`
    );
  });

  const discoveredClassIds = magnificPopupLinks.flatMap((link) =>
    [...link.classList].filter((className) =>
      className.startsWith("magnific-popup-iframe-")
    )
  );
  const classIds = [...new Set(discoveredClassIds)];

  for (const classId of classIds) {
    $(`.${classId}`).magnificPopup({
      type: "iframe",

      iframe: {
        markup:
          '<div class="mfp-iframe-scaler mfp-loader">' +
          '<div class="mfp-close"></div>' +
          '<iframe class="mfp-iframe" title="Embedded content" frameborder="0" allowfullscreen></iframe>' +
          "</div>"
      },

      gallery: {
        enabled: true,
        preload: [0, 2],
        navigateByImgClick: true,
        arrowMarkup:
          '<button title="%title%" type="button" class="mfp-arrow mfp-arrow-%dir%"></button>',
        tPrev: "Previous (Left arrow key)",
        tNext: "Next (Right arrow key)",
        tCounter: '<span class="mfp-counter">%curr% of %total%</span>'
      }
    });
  }
});
