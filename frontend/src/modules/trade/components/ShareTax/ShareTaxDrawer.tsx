import { useEffect, useState } from 'react'

import { Drawer } from '../../../../core/components/Drawer/Drawer'
import { fetchShareTax } from '../../api'
import { taxCsv, yearLabel } from '../../lib/tax'
import type { ShareTaxOut } from '../../types'
import { ShareTax } from './ShareTax'

interface Got {
  /** the year asked for; undefined: nothing has come yet */
  year?: number | null
  data: ShareTaxOut | null
  failed: string | null
}

/** hands the report to the browser as a file, made here from the rows on the page */
function download(report: ShareTaxOut): void {
  const url = URL.createObjectURL(new Blob([taxCsv(report)], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `shares-tax-${yearLabel(report.year)}.csv`
  link.click()
  URL.revokeObjectURL(url)
}

/** The Equity menu's Tax report pane: asked for when it opens and when the year changes. */
export function ShareTaxDrawer({ onClose }: { onClose: () => void }) {
  const [year, setYear] = useState<number | null>(null)
  const [got, setGot] = useState<Got>({ data: null, failed: null })
  useEffect(() => {
    const ctl = new AbortController()
    fetchShareTax(year, ctl.signal)
      .then((data) => {
        setGot({ year, data, failed: null })
      })
      .catch((e: unknown) => {
        if (ctl.signal.aborted) return
        setGot({
          year,
          data: null,
          failed: e instanceof Error ? e.message : 'could not be fetched',
        })
      })
    return () => {
      ctl.abort()
    }
  }, [year])
  const mine = got.year === year
  return (
    <Drawer
      name="Tax report"
      subtitle="a tax year’s sales of shares"
      width="wide"
      onClose={onClose}
    >
      <ShareTax
        data={mine ? got.data : null}
        failed={mine ? got.failed : null}
        year={year}
        onYear={setYear}
        onDownload={download}
      />
    </Drawer>
  )
}
