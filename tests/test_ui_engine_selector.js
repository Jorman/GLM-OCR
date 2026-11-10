const fs = require('fs');
const path = require('path');
const assert = require('assert');

const rootDir = path.resolve(__dirname, '..');

function testHtmlEngineSelectorAndBranding() {
    const htmlPath = path.join(rootDir, 'static', 'index.html');
    const html = fs.readFileSync(htmlPath, 'utf8');

    assert(
        html.includes('Baidu Unlimited-OCR') || html.includes('Baidu Unlimited OCR'),
        'index.html must feature Baidu Unlimited-OCR branding'
    );
    assert(
        !html.includes('GLM-OCR Studio |'),
        'index.html title must not be GLM-OCR Studio'
    );
    assert(
        html.includes('id="select-engine"') || html.includes('id="engine-select"'),
        'index.html must contain engine selector dropdown'
    );
    assert(
        html.includes('value="baidu"') && html.includes('value="datalab"'),
        'index.html engine selector must include baidu and datalab options'
    );
    assert(
        html.includes('id="setting-datalab-api-key"') || html.includes('id="input-datalab-api-key"'),
        'index.html must have input for Datalab API key'
    );
    assert(
        html.includes('id="btn-test-datalab"'),
        'index.html must have button to test Datalab connection'
    );
    assert(
        html.includes('https://www.datalab.to/app/keys'),
        'index.html must include link to obtain Datalab API key'
    );
    assert(
        html.includes('20') && (html.includes('Consiglio') || html.includes('consigliato') || html.includes('PDF')),
        'index.html must include advice/callout for large PDFs'
    );
    console.log('✓ testHtmlEngineSelectorAndBranding passed');
}

function testJsEngineRoutingAndDatalab() {
    const jsPath = path.join(rootDir, 'static', 'js', 'app.js');
    const js = fs.readFileSync(jsPath, 'utf8');

    assert(
        js.includes('engine') || js.includes('ocr_engine'),
        'app.js must track engine in state/settings'
    );
    assert(
        js.includes('/api/datalab/test'),
        'app.js must call /api/datalab/test endpoint'
    );
    assert(
        js.includes('engine=') || js.includes('"engine"'),
        'app.js must pass engine to OCR requests / SSE streams'
    );
    console.log('✓ testJsEngineRoutingAndDatalab passed');
}

function runAll() {
    console.log('Running Engine Selector & UI Tests...');
    testHtmlEngineSelectorAndBranding();
    testJsEngineRoutingAndDatalab();
    console.log('ALL ENGINE SELECTOR & UI TESTS PASSED!');
}

runAll();
