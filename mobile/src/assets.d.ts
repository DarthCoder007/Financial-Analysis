/** Bundled pictures: Metro turns them into an asset id. */
declare module '*.png' {
  const source: number;
  export default source;
}
