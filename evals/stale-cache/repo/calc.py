def add(a, b):
    return a + b


def mul(a, b):
    result = 0
    for _ in range(abs(a)):
        result += b
    return result
