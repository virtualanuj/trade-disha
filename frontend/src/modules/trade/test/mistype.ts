import { fireEvent } from '@testing-library/react'

/** Type something that is no number in a number box: the browser then gives an empty value and
 * says the input is bad, which jsdom does not do by itself. */
export function mistype(box: HTMLElement): void {
  Object.defineProperty(box, 'validity', { configurable: true, value: { badInput: true } })
  fireEvent.change(box, { target: { value: '' } })
}
