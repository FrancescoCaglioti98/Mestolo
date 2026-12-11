/**
 * ESLint rule `mestolo/no-literal-ui-text` (T04): UI texts must come from the
 * translation files (`src/locales/{it,en}/<feature>.json`, CLAUDE.md), never be
 * written in the JSX. It reports:
 * - JSX text containing a letter (`<p>Ciao</p>`);
 * - string literals / templates with a letter rendered as JSX children (`<p>{'Ciao'}</p>`);
 * - string literals with a letter in text-bearing attributes
 *   (`aria-label="Chiudi"`, `title`, `placeholder`, `alt`, `label`, …).
 * Punctuation, numbers and symbols (`·`, `—`, `×`) are allowed. A real exception
 * needs an `eslint-disable-next-line` comment with the reason.
 */
const LETTER = /\p{L}/u;

const TEXT_ATTRIBUTES = new Set([
  'alt',
  'aria-description',
  'aria-label',
  'aria-placeholder',
  'aria-roledescription',
  'aria-valuetext',
  'altText',
  'description',
  'label',
  'placeholder',
  'title',
]);

function hasLetter(value) {
  return typeof value === 'string' && LETTER.test(value);
}

function isTextExpression(node) {
  if (!node) return false;
  if (node.type === 'Literal') return hasLetter(node.value);
  if (node.type === 'TemplateLiteral') return node.quasis.some((quasi) => hasLetter(quasi.value.cooked));
  return false;
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: { description: 'Disallow hardcoded UI text in JSX: use the translation files.' },
    messages: {
      text: 'Hardcoded UI text "{{text}}": move it to src/locales/{it,en}/<feature>.json and use t().',
    },
    schema: [],
  },
  create(context) {
    const report = (node, text) =>
      context.report({ node, messageId: 'text', data: { text: String(text).trim().slice(0, 40) } });
    return {
      JSXText(node) {
        if (hasLetter(node.value)) report(node, node.value);
      },
      JSXExpressionContainer(node) {
        const parent = node.parent?.type;
        if ((parent === 'JSXElement' || parent === 'JSXFragment') && isTextExpression(node.expression)) {
          report(node, node.expression.type === 'Literal' ? node.expression.value : '`…`');
        }
      },
      JSXAttribute(node) {
        const name = node.name.type === 'JSXIdentifier' ? node.name.name : null;
        if (!name || !TEXT_ATTRIBUTES.has(name) || !node.value) return;
        const value = node.value.type === 'JSXExpressionContainer' ? node.value.expression : node.value;
        if (isTextExpression(value)) report(node, value.type === 'Literal' ? value.value : '`…`');
      },
    };
  },
};
