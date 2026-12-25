import { formatLabel } from './util';

export class Greeter {
  constructor(private prefix: string) {}

  greet(name: string): string {
    return `${this.prefix}${formatLabel(name)}`;
  }
}

export function welcome(name: string): string {
  const greeter = new Greeter('Hello, ');
  return greeter.greet(name);
}
