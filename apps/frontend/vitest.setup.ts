// Component tests (jsdom) wait for the DOM with findBy*/waitFor. testing-library
// gives up after 1 s by default, which a loaded CI box or laptop overshoots:
// the form tests failed that way while the Python suites ran alongside.
if (typeof document !== 'undefined') {
  const { configure } = await import('@testing-library/react')
  configure({ asyncUtilTimeout: 10_000 })
}

export {}
