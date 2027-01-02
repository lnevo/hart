// The address of fonts.css's web fonts, for a page's <head>.
import css from "./fonts.css?raw";

export const fontsHref = /@import url\("([^"]+)"\)/.exec(css)[1];
