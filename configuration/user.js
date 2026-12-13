// Required for userChrome.css, userContent.css, and context-fill window button SVGs.
user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);
user_pref("svg.context-properties.content.enabled", true);

// Read color-scheme and accent-color live from the freedesktop Settings portal.
user_pref("widget.use-xdg-desktop-portal.settings", 1);

// Overlay scrollbars matching Meridian's flat layout density.
user_pref("widget.gtk.overlay-scrollbars.enabled", true);

// Optional manual overrides (set true in about:config or uncomment here):
// user_pref("meridian.accent.teal", false);
// user_pref("meridian.accent.blue", false);
// user_pref("meridian.accent.violet", false);
// user_pref("meridian.accent.pink", false);
// user_pref("meridian.accent.orange", false);
// user_pref("meridian.accent.amber", false);
// user_pref("meridian.accent.green", false);
// user_pref("meridian.accent.slate", false);
// user_pref("meridian.corners.none", false);
// user_pref("meridian.corners.small", false);
// user_pref("meridian.corners.default", false);
// user_pref("meridian.corners.large", false);
// user_pref("meridian.corners.largest", false);
// user_pref("meridian.corners.simple", false);
// user_pref("meridian.surfaces.tint.off", false);
// user_pref("meridian.surfaces.tint.subtle", false);
// user_pref("meridian.surfaces.tint.default", false);
// user_pref("meridian.surfaces.tint.strong", false);
// user_pref("meridian.shadows.enabled", false);
// user_pref("meridian.shadows.disabled", false);
// user_pref("meridian.font.system", false);
