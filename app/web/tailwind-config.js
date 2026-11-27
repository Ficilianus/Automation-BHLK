// Konfigurasi tema Tailwind persis dari desain Stitch Hidro Toolkit
window.tailwind = window.tailwind || {};
tailwind.config = {
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        "on-secondary-fixed": "#00174b",
        "on-background": "#131b2e",
        "outline": "#757682",
        "surface-container-low": "#f2f3ff",
        "on-secondary-container": "#fefcff",
        "background": "#faf8ff",
        "tertiary": "#735c00",
        "secondary-fixed": "#dbe1ff",
        "on-error-container": "#93000a",
        "surface-container-high": "#e2e7ff",
        "secondary-fixed-dim": "#b4c5ff",
        "surface-variant": "#dae2fd",
        "secondary": "#0051d5",
        "on-primary": "#ffffff",
        "on-secondary-fixed-variant": "#003ea8",
        "outline-variant": "#c5c5d3",
        "surface-dim": "#d2d9f4",
        "error": "#ba1a1a",
        "on-primary-fixed-variant": "#264191",
        "inverse-on-surface": "#eef0ff",
        "on-tertiary": "#ffffff",
        "on-primary-container": "#90a8ff",
        "surface-container": "#eaedff",
        "surface-container-lowest": "#ffffff",
        "tertiary-container": "#cea700",
        "on-tertiary-container": "#4e3e00",
        "primary-fixed-dim": "#b6c4ff",
        "on-tertiary-fixed-variant": "#574500",
        "on-surface": "#131b2e",
        "primary-fixed": "#dce1ff",
        "on-secondary": "#ffffff",
        "surface": "#faf8ff",
        "primary-container": "#1e3a8a",
        "primary": "#00236f",
        "surface-tint": "#4059aa",
        "on-tertiary-fixed": "#231b00",
        "on-error": "#ffffff",
        "surface-bright": "#faf8ff",
        "inverse-primary": "#b6c4ff",
        "error-container": "#ffdad6",
        "secondary-container": "#316bf3",
        "inverse-surface": "#283044",
        "surface-container-highest": "#dae2fd",
        "on-surface-variant": "#444651",
        "tertiary-fixed": "#ffe083",
        "on-primary-fixed": "#00164e",
        "tertiary-fixed-dim": "#eec200"
      },
      borderRadius: {
        DEFAULT: "0.25rem",
        lg: "0.5rem",
        xl: "0.75rem",
        full: "9999px"
      },
      spacing: {
        "margin-compact": "1.25rem",
        "space-md": "1rem",
        "space-lg": "1.5rem",
        "gutter-dense": "1rem",
        "space-xl": "2rem",
        "margin": "2rem",
        "space-sm": "0.5rem",
        "gutter": "1.5rem",
        "space-xs": "0.25rem"
      },
      fontFamily: {
        "body-sm": ["Inter", "sans-serif"],
        "body-lg": ["Inter", "sans-serif"],
        "headline-lg": ["Inter", "sans-serif"],
        "label-sm": ["Inter", "sans-serif"],
        "code-md": ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
        "body-md": ["Inter", "sans-serif"],
        "code-sm": ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
        "headline-md": ["Inter", "sans-serif"],
        "headline-xl": ["Inter", "sans-serif"],
        "label-md": ["Inter", "sans-serif"]
      },
      fontSize: {
        "body-sm": ["12px", { lineHeight: "16px", fontWeight: "400" }],
        "body-lg": ["16px", { lineHeight: "24px", fontWeight: "400" }],
        "headline-lg": ["24px", { lineHeight: "32px", letterSpacing: "-0.015em", fontWeight: "600" }],
        "label-sm": ["11px", { lineHeight: "14px", letterSpacing: "0.03em", fontWeight: "600" }],
        "code-md": ["13px", { lineHeight: "20px", fontWeight: "400" }],
        "body-md": ["14px", { lineHeight: "20px", fontWeight: "400" }],
        "code-sm": ["11px", { lineHeight: "16px", fontWeight: "500" }],
        "headline-md": ["18px", { lineHeight: "26px", letterSpacing: "-0.01em", fontWeight: "600" }],
        "headline-xl": ["30px", { lineHeight: "38px", letterSpacing: "-0.02em", fontWeight: "700" }],
        "label-md": ["13px", { lineHeight: "18px", fontWeight: "500" }]
      }
    }
  }
};
