import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
  ConnectorProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { equalDistribute } from '../algorithms/equal-distribute.js';

/**
 * Compose a timeline layout.
 *
 * Structure:
 * - Title at top
 * - Horizontal timeline with events
 * - Alternating above/below placement for labels
 */
export function composeTimeline(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // ELEMENT 1: Title
  if (slide.title) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: SLIDE.TITLE_Y,
      w: SLIDE.CONTENT_W,
      h: SLIDE.TITLE_H,
      props: {
        content: slide.title,
        fontSize: TYPE_SCALE.h1,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'slide_title',
        weight: 'primary',
      },
      hierarchy: {
        depth: 0,
        visual_priority: 1.0,
        reading_order: 1,
      },
    });
  }

  // Get timeline events from events array or steps (fallback)
  // Normalize to a common format
  const rawEvents = slide.events || slide.steps || [];
  const events = rawEvents.map(e => ({
    label: (e as { title?: string; date?: string; label?: string }).title ||
           (e as { date?: string }).date ||
           (e as { label?: string }).label || '',
    description: (e as { body?: string; description?: string }).body ||
                 (e as { description?: string }).description,
  }));
  const eventCount = Math.min(events.length, 6);

  if (eventCount === 0) {
    return elements;
  }

  const timelineY = 2.8; // Center line Y position
  const lineStartX = SLIDE.MARGIN + 0.3;
  const lineEndX = SLIDE.MARGIN + SLIDE.CONTENT_W - 0.3;
  const lineW = lineEndX - lineStartX;

  // ELEMENT 2: Main timeline line
  elements.push({
    id: id(),
    type: 'shape',
    x: lineStartX,
    y: timelineY - 0.02,
    w: lineW,
    h: 0.04,
    props: {
      shape: 'RECTANGLE',
      fill: P.accent,
    } as ShapeProps,
    semantic: {
      role: 'timeline_axis',
      weight: 'structural',
    },
  });

  // ELEMENT 3: Timeline arrow end
  elements.push({
    id: id(),
    type: 'shape',
    x: lineEndX - 0.1,
    y: timelineY - 0.12,
    w: 0.25,
    h: 0.24,
    props: {
      shape: 'TRIANGLE',
      fill: P.accent,
      rotation: 90,
    } as ShapeProps,
    semantic: {
      role: 'timeline_arrow',
      weight: 'decorative',
    },
  });

  // Calculate event positions
  const positions = equalDistribute(eventCount, lineStartX, lineW - 0.3, GAP.SM);

  for (let i = 0; i < eventCount; i++) {
    const event = events[i];
    const pos = positions[i];
    const eventX = pos.x + pos.w / 2;
    const isAbove = i % 2 === 0;

    // Event dot - calculate position once for alignment
    const dotSize = 0.2;
    const dotX = eventX - dotSize / 2;
    const dotY = timelineY - dotSize / 2;

    elements.push({
      id: id(),
      type: 'shape',
      x: dotX,
      y: dotY,
      w: dotSize,
      h: dotSize,
      props: {
        shape: 'OVAL',
        fill: P.accent,
      } as ShapeProps,
      semantic: {
        role: 'timeline_marker',
        weight: 'secondary',
        group_id: 'events',
        group_position: i + 1,
      },
    });

    // Connector line to label - aligned with dot
    const connectorW = dotSize;  // Match dot width for alignment
    const connectorH = 0.5;
    elements.push({
      id: id(),
      type: 'shape',
      x: dotX,  // Same X as dot for perfect alignment
      y: isAbove ? dotY - connectorH : dotY + dotSize,
      w: connectorW,
      h: connectorH,
      props: {
        shape: 'RECTANGLE',
        fill: P.textMuted,
        opacity: 0.5,
      } as ShapeProps,
      semantic: {
        role: 'connector',
        weight: 'decorative',
      },
    });

    // Event label (date/title) - centered on dot
    const labelW = pos.w + 0.3;
    const labelH = 0.35;
    const labelY = isAbove ? dotY - connectorH - labelH : dotY + dotSize + connectorH;

    elements.push({
      id: id(),
      type: 'text',
      x: (dotX + dotSize / 2) - labelW / 2,
      y: labelY,
      w: labelW,
      h: labelH,
      props: {
        content: event.label,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'center',
        valign: isAbove ? 'bottom' : 'top',
      } as TextProps,
      semantic: {
        role: 'event_label',
        weight: 'secondary',
        group_id: 'events',
        group_position: i + 1,
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.85,
        reading_order: i + 2,
      },
    });

    // Event description (optional) - centered on dot
    if (event.description) {
      const descY = isAbove ? labelY - 0.5 : labelY + labelH;
      elements.push({
        id: id(),
        type: 'text',
        x: (dotX + dotSize / 2) - labelW / 2,
        y: descY,
        w: labelW,
        h: 0.5,
        props: {
          content: event.description,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.textMuted,
          align: 'center',
          valign: isAbove ? 'bottom' : 'top',
        } as TextProps,
        semantic: {
          role: 'event_description',
          weight: 'tertiary',
          group_id: 'events',
          group_position: i + 1,
        },
      });
    }
  }

  return elements;
}
