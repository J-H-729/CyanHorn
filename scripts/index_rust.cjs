const {main} = require("../src/osinsight/verification/rust_syntax.cjs");

main().catch(error => { console.error(error.message); process.exitCode = 1; });
