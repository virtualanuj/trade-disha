import { chosenApps } from './choose'

/* Which app files a page is built from (`TRADEDISHA_APP`, spec §11.4). */

describe('chosenApps', () => {
  it.each([
    ['full', ['full']],
    ['nse', ['nse']],
    ['nse,shares', ['nse', 'shares']],
    ['bullion,shares,nse', ['nse', 'shares', 'bullion']],
    ['bullion,nse', ['nse', 'bullion']],
    [' bullion , nse, nse', ['nse', 'bullion']],
    ['bullion,', ['bullion']],
  ])('reads %j in the apps’ one order', (typed, apps) => {
    expect(chosenApps(typed)).toEqual(apps)
  })

  it.each(['nope', 'nse,nope', '', ','])('refuses %j and names the apps there are', (typed) => {
    expect(() => chosenApps(typed)).toThrow(/the page is built for full, nse, shares, bullion/)
  })

  it.each(['full,nse', 'bullion,full'])('refuses full in a list (%j)', (typed) => {
    expect(() => chosenApps(typed)).toThrow(/full has every app in it already/)
  })
})
