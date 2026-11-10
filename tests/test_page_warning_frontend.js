const fs = require('fs');
const path = require('path');
const assert = require('assert');

function runTests() {
    console.log("Running Frontend Page Warning & Abort Tests...");
    const appJsPath = path.join(__dirname, '../static/js/app.js');
    const appJs = fs.readFileSync(appJsPath, 'utf8');

    // 1. Verifica che app.js gestisca lo stato 'completed_with_warning' nelle miniature
    assert(
        appJs.includes('completed_with_warning'),
        "app.js deve riconoscere lo stato 'completed_with_warning'"
    );

    // 2. Verifica che il badge di stato mostri l'avviso
    assert(
        appJs.includes('Completato con avviso') || appJs.includes('Completata con avviso'),
        "app.js deve mostrare l'etichetta 'Completato con avviso' per lo status badge"
    );

    // 3. Verifica la presenza del log in console per le pagine con avviso
    assert(
        appJs.includes('console.warn') || appJs.includes('console.info') || appJs.includes('console.log'),
        "app.js deve registrare un avviso nella console del browser"
    );

    console.log("ALL FRONTEND WARNING TESTS PASSED!");
}

runTests();
