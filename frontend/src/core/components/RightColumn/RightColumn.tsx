import type { ReactNode } from 'react'

import { DEFAULT_LAYOUT, LIMITS } from '../../lib/layout'
import { Divider } from '../Divider/Divider'
import { SidePanel, SideStrip, type StripItem } from '../SidePanel/SidePanel'

interface Props {
  /** the option chain's panel (the MCX options on a metal tab); null where there is none */
  chain: ReactNode
  /** its name on the strip: "option chain", "MCX options" */
  chainName: string
  chainMinimised: boolean
  /** the headlines' panel */
  news: ReactNode
  newsMinimised: boolean
  /** a strip button: expand that panel */
  onOpen: (id: 'chain' | 'news') => void
  /** pixels */
  width: number
  onWidth: (width: number) => void
  /** pixels, while both panels are expanded */
  newsHeight: number
  onNewsHeight: (height: number) => void
  /** classes for the chain's slot: the dimming of stale prices, which headlines do not get */
  chainClassName?: string
}

/**
 * The right-hand column (spec §11.1 "Right column with headlines"): the option chain on
 * top, the headlines below. An expanded panel fills the column unless both are expanded,
 * when a divider sets the headlines' height. A minimised one leaves the column for the
 * narrow strip on the right edge (E72), whose button brings it back; with nothing
 * expanded the strip is all there is.
 */
export function RightColumn({
  chain,
  chainName,
  chainMinimised,
  news,
  newsMinimised,
  onOpen,
  width,
  onWidth,
  newsHeight,
  onNewsHeight,
  chainClassName = '',
}: Props) {
  const hasChain = chain !== null
  const chainOpen = hasChain && !chainMinimised
  const newsOpen = !newsMinimised
  const both = chainOpen && newsOpen
  const strip: StripItem[] = []
  if (hasChain && chainMinimised) {
    strip.push({
      name: chainName,
      onShow: () => {
        onOpen('chain')
      },
    })
  }
  if (newsMinimised) {
    strip.push({
      name: 'headlines',
      onShow: () => {
        onOpen('news')
      },
    })
  }

  return (
    <>
      {chainOpen || newsOpen ? (
        <>
          <Divider
            orientation="vertical"
            label="Option chain width"
            value={width}
            min={LIMITS.chainMin}
            max={LIMITS.chainMax}
            onDrag={(d) => {
              onWidth(width - d)
            }}
            onReset={() => {
              onWidth(DEFAULT_LAYOUT.chainWidth)
            }}
          />
          <SidePanel width={width}>
            <div className="flex min-h-0 flex-1 flex-col gap-3">
              {chainOpen ? (
                <div
                  className={`min-h-0 flex-1 ${chainClassName}`}
                  data-testid="right-chain"
                  data-fill="true"
                >
                  {chain}
                </div>
              ) : null}
              {both ? (
                <Divider
                  orientation="horizontal"
                  label="Headlines height"
                  value={newsHeight}
                  min={LIMITS.newsMin}
                  max={LIMITS.newsMax}
                  onDrag={(d) => {
                    onNewsHeight(newsHeight - d)
                  }}
                  onReset={() => {
                    onNewsHeight(DEFAULT_LAYOUT.newsHeight)
                  }}
                />
              ) : null}
              {newsOpen ? (
                <div
                  className={both ? 'shrink-0' : 'min-h-0 flex-1'}
                  style={both ? { height: newsHeight, maxHeight: '70%' } : undefined}
                  data-testid="right-news"
                  data-fill={both ? undefined : 'true'}
                >
                  {news}
                </div>
              ) : null}
            </div>
          </SidePanel>
        </>
      ) : null}
      <SideStrip items={strip} />
    </>
  )
}
