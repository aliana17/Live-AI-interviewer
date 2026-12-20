const testBuild = process.env.COACH_TEST_DIST_DIR;
export default {
  distDir: testBuild || '.next',
  ...(testBuild ? { typescript: { tsconfigPath: 'tsconfig.e2e.json' } } : {}),
};
