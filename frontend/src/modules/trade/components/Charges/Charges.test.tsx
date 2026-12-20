import { fireEvent, render, screen } from '@testing-library/react'

import { Charges } from './Charges'

const charges = [
  { name: 'Brokerage', amount: 40 },
  { name: 'Transaction tax', amount: 14.79 },
  { name: 'GST', amount: 8.32 },
]

describe('Charges', () => {
  it('shows the total, and each line once opened', () => {
    render(<Charges label="Charges" charges={charges} total={63.11} />)
    expect(screen.getByTestId('charges')).toHaveTextContent('₹63')
    expect(screen.queryByText('Brokerage')).not.toBeInTheDocument()

    const toggle = screen.getByRole('button', { name: /Charges/ })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByTestId('charge-lines')).toHaveTextContent(
      'Brokerage₹40.00Transaction tax₹14.79GST₹8.32',
    )
  })

  it('has nothing to open before there is a price', () => {
    render(<Charges label="Charges" charges={[]} total={null} />)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    expect(screen.getByTestId('charges')).toHaveTextContent('—')
  })
})
