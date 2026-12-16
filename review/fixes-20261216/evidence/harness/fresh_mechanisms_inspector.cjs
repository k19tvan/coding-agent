const fs = require('fs');
const path = require('node:path');
const {chromium} = require('/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/context-browser/node_modules/playwright');
const root = '/workspace/uit/nhom-20';
const reviewRoot = process.env.REVIEW_ROOT || root + '/review';
const evidence = process.env.REVIEW_MCP_EVIDENCE || root + '/review/evidence/fresh-mechanisms-20261216-uc05-uc11';
const casePath = process.env.REVIEW_MCP_CASE || root + '/review/usecase_11/testcase_external-stdio';
const inspectorOrigin = process.env.INSPECTOR_ORIGIN || 'http://127.0.0.1:6274';
const serverName = process.env.INSPECTOR_SERVER || 'fresh-repo-tools-20261216';
fs.mkdirSync(casePath, {recursive: true});
const executablePath = '/home/enn/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
const observations = {
  timestamp: new Date().toISOString(),
  channel: 'Official MCP Inspector v2.13.0 UI, real independent STDIO process, deterministic dummy fixture, no LLM',
  inspector_origin: inspectorOrigin,
  application_origin: 'http://localhost:8000',
  actions: [],
  snapshots: [],
  network: [],
};

(async () => {
  const browser = await chromium.launch({executablePath, headless: true, args: ['--no-sandbox']});
  const page = await browser.newPage({viewport: {width: 1700, height: 1200}, acceptDownloads: true});
  page.on('response', async response => {
    if (response.url().includes('/api/')) {
      try {
        observations.network.push({url: response.url(), status: response.status(), body: await response.json()});
      } catch {}
    }
  });
  async function snapshot(id, file) {
    await page.waitForTimeout(150);
    const text = await page.locator('body').innerText();
    observations.snapshots.push({id, text, file});
    await page.screenshot({path: casePath + '/' + file, fullPage: true});
    console.log(id, text.includes('Connected') ? 'connected' : 'NOT CONNECTED');
    return text;
  }
  async function tool(name, fields, id, file) {
    await page.getByText('Tools', {exact: true}).click();
    const closeResults = page.getByRole('button', {name: 'Close results', exact: true});
    if (await closeResults.isVisible()) await closeResults.click();
    await page.getByRole('button', {name, exact: true}).click();
    for (const [label, value] of Object.entries(fields)) {
      await page.getByRole('textbox', {name: label, exact: true}).fill(value);
    }
    observations.actions.push({kind: 'tools/call', name, fields});
    const execute = page.getByRole('button', {name: 'Execute Tool', exact: true});
    await execute.click();
    await execute.waitFor({state: 'hidden'});
    return await snapshot(id, file);
  }
  try {
    observations.application_model = await (await page.request.get('http://localhost:8000/api/info')).json();
    await page.goto(inspectorOrigin + '/?MCP_INSPECTOR_API_TOKEN=dummy-review-inspector-ui');
    const connect = page.getByLabel(`Connect or disconnect "${serverName}"`, {exact: true});
    await connect.focus();
    await connect.press('Space');
    await page.getByText('Connected', {exact: true}).waitFor();
    observations.actions.push({kind: 'connect', transport: 'stdio', server: serverName,
      action: 'Focus actual connection switch and press Space'});
    await page.getByText('Tools', {exact: true}).click();
    await page.getByRole('button', {name: 'read_file', exact: true}).waitFor();
    await snapshot('connected-tools', 'ui-inspector-tools.png');
    const read = await tool('read_file', {'File Path': 'calc.py'}, 'read-file-success', 'ui-inspector-read.png');
    if (!read.includes('def add(a, b)')) throw new Error('Actual read_file result is absent');
    fs.copyFileSync(casePath + '/ui-inspector-read.png', reviewRoot + '/usecase_11/overview.png');
    await tool('list_files', {}, 'list-files-success', 'ui-inspector-list.png');
    await tool('search_code', {Query: 'add'}, 'search-code-success', 'ui-inspector-search.png');
    const denied = await tool('run_tests', {}, 'read-scope-execute-denied', 'ui-inspector-run-tests-denied.png');
    if (!denied.includes("Scope 'execute' required")) throw new Error('Expected actual scope denial missing');
    const passed = await tool('run_tests', {'Client Token': 'dummy-inspector-executor'},
      'execute-tests-success', 'ui-inspector-run-tests-passed.png');
    if (!passed.includes('"passed": 1')) throw new Error('Actual executed test result missing');
    const traversal = await tool('read_file', {'File Path': '../../outside-dummy.py'},
      'traversal-denied', 'ui-inspector-traversal-denied.png');
    if (!traversal.includes('Security policy denial')) throw new Error('Actual traversal denial missing');
    const env = await tool('read_file', {'File Path': '.env'}, 'dummy-env-denied', 'ui-inspector-env-denied.png');
    if (!env.includes('security denylist')) throw new Error('Actual dummy .env denial missing');
    await page.getByText('Resources', {exact: true}).click();
    await page.getByRole('button', {name: 'get_repo_tree', exact: true}).click();
    await page.waitForTimeout(400);
    let readResource = page.getByRole('button', {name: 'Read Resource', exact: true});
    if (await readResource.isVisible()) await readResource.click();
    await page.waitForTimeout(300);
    observations.actions.push({kind: 'resources/read', uri: 'repo://tree', action: 'Click get_repo_tree in actual resource list'});
    await snapshot('resource-tree', 'ui-inspector-tree.png');
    await page.getByRole('button', {name: 'get_agents_rule', exact: true}).click();
    await page.waitForTimeout(400);
    readResource = page.getByRole('button', {name: 'Read Resource', exact: true});
    if (await readResource.isVisible()) await readResource.click();
    await page.waitForTimeout(300);
    observations.actions.push({kind: 'resources/read', uri: 'repo://agents_rule', action: 'Click get_agents_rule in actual resource list'});
    await snapshot('resource-agents', 'ui-inspector-resources.png');
    const downloadPromise = page.waitForEvent('download', {timeout: 10000});
    await page.getByRole('button', {name: 'Export', exact: true}).click();
    const download = await downloadPromise;
    await download.saveAs(evidence + '/inspector-protocol-export.json');
    observations.protocol_export = path.relative(root, evidence + '/inspector-protocol-export.json');
    await snapshot('protocol-history', 'ui-inspector-protocol.png');
    observations.completed = true;
  } catch (error) {
    observations.completed = false;
    observations.error = String(error);
    await page.screenshot({path: casePath + '/ui-inspector-unexpected-result.png', fullPage: true});
    throw error;
  } finally {
    await browser.close();
    fs.writeFileSync(evidence + '/inspector-ui-observations.json', JSON.stringify(observations, null, 2));
  }
})().catch(error => {console.error(error); process.exit(1);});
