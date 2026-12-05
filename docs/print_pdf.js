// node docs/print_pdf.js  -> docs/technical-description.pdf (needs: npm i playwright, or a preinstalled one)
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.goto('file://' + path.resolve(__dirname, 'technical-description.html'));
  await p.pdf({ path: path.resolve(__dirname, 'technical-description.pdf'), format: 'A4', printBackground: true,
                preferCSSPageSize: true });
  await b.close();
})();
