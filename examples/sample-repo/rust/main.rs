mod math;
mod service;

fn main() {
    let total = service::checkout(3, 4);
    let double = math::add(total, total);
    println!("total = {total}, double = {double}");
}
