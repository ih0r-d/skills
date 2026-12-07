# UI and Interaction Design

Start with the user, their task, and the target platform. Reuse the product's existing components,
navigation conventions, and design tokens. For each changed flow, identify the entry point, key
actions, feedback, and recovery. Cover loading, empty, error, disabled, offline, and success states
where they affect the task. Document proposed navigation and layout with a wireframe only when it
helps settle a decision. Use permitted visual references for identifiable patterns and explain which
parts apply to the product. Follow the product's own visual identity.

## Platform considerations

| Surface | Consider for the affected flow                                                                                      | Primary guidance                                                                                                                                                                 |
| ------- | ------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Desktop | Window and dialog ownership, menus and shortcuts, focus restoration, resizing, and multiple displays when relevant. | [Apple Human Interface Guidelines](https://developer.apple.com/design/human-interface-guidelines/), [Windows app design](https://learn.microsoft.com/en-us/windows/apps/design/) |
| Web     | Responsive reflow, navigation and history, zoom, input modes, semantic controls, and keyboard operation.            | [W3C WAI design guidance](https://www.w3.org/WAI/tips/designing/), [WCAG](https://www.w3.org/WAI/standards-guidelines/wcag/)                                                     |
| Mobile  | Touch target size, back navigation, safe areas, orientation, permissions, and recovery after interruptions.         | [Apple Human Interface Guidelines](https://developer.apple.com/design/human-interface-guidelines/), [Android mobile design](https://developer.android.com/design/ui/mobile)      |

Treat these as sources for the selected platform and version. Use the project's applicable
accessibility target and native accessibility APIs. Where the product has no stated target, identify
material criteria and surface decisions that affect acceptance.

## Verification

- Define observable checks for the changed task, including keyboard or alternate input, visible
  focus and sensible focus order, accessible names and announcements, readable contrast, and scaling
  or reflow where applicable. Provide cues beyond color and respect reduced-motion preferences where
  the interface uses motion.
- Pair automated checks with task-based keyboard and assistive-technology checks where they are
  needed. Record platforms, viewport or device conditions, and which human or device checks still
  need evidence.

For example, link a saved-searches criterion to the existing panel and its request states in the
current specification or plan. Use the existing status and retry controls. A reviewer can hold
the response pending to check the loading announcement, return names or an empty list to check
both success paths, and force an error to check recovery. Exercise keyboard focus and activation
on Retry. If only markup was inspected, record keyboard operation as unobserved. An empty message
during a pending request leaves the loading criterion unmet.
