import {readFileSync} from 'node:fs'
import {analyzeRun} from './analyze-run.mjs'

const run=JSON.parse(readFileSync(process.argv[2],'utf8'))
console.log(JSON.stringify(analyzeRun(run,process.argv[3],process.argv[4]),null,2))
