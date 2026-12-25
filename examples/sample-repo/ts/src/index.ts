import { Greeter, welcome } from './greeter';

export function run(names: string[]): string[] {
  const greeter = new Greeter('Hi, ');
  return names.map((name) => `${greeter.greet(welcome(name))}`);
}

export const shout = (name: string): string => `${welcome(name)}!`;

export function runAll(names: string[]): string[] {
  return run(names);
}
