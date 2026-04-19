const add_two_numbers = (a, b) => a + b;

def calculate_data(): 
    try:
        print(1 / 0)
    except ZeroDivisionError:
        print("Caught a division by zero error.")

if __name__ == "__main__":
    calculate_data()
    add_two_numbers(a, b)
    print(add_two_numbers(a, b))
