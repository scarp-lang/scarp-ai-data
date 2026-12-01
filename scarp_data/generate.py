"""Original parameterized candidates; expected outcomes are hypotheses until executed."""
from .core import make, check_all
from .algorithms import algorithms

# Each family stays in one split. These are deliberately not claimed as diverse
# natural-language tasks just because their numeric parameters differ.
def generate():
    out = []
    def add(f,p,c,v,d='beginner'):
        out.append(make(f,p,c,str(v)+'\n',d))
    for a,b,c in [(3,5,7),(4,9,2),(8,2,6),(11,3,4),(12,5,3),(13,7,2),(21,4,5),(2,8,11)]:
        add('precedence',f'Print {a} plus {b} times {c}, using normal operator precedence.',f'print({a} + {b} * {c});\n',a+b*c)
        add('grouping',f'Print the product of the sum of {a} and {b} with {c}.',f'print(({a} + {b}) * {c});\n',(a+b)*c)
    for a,b in [(8,3),(17,5),(25,4),(39,7),(55,9),(81,8),(101,6),(123,11)]:
        add('integer_division',f'Print the integer quotient of {a} divided by {b}.',f'print({a} / {b});\n',a//b)
        add('negative_division',f'Print the integer quotient of negative {a} divided by {b}.',f'print(-{a} / {b});\n',-(a//b))
        add('comparison',f'Print whether {b} is at least {a}.',f'print({b} >= {a});\n','false')
        add('comparison_true',f'Print whether {a} exceeds {b}.',f'print({a} > {b});\n','true')
        add('mutable_accumulation',f'Initialize a mutable value to {a}, increase it by {b}, and print it.',f'var total = {a};\ntotal += {b};\nprint(total);\n',a+b)
        add('short_circuit',f'Print false using a conjunction that must skip division of {a} by zero.',f'print(false and {a} / 0 == {b});\n','false','intermediate')
    for n in range(3,13):
        add('sum_loop',f'Use a while loop to print the sum of integers from 1 to {n}.',f'var index = 0;\nvar total = 0;\nwhile index < {n} {{\n    index += 1;\n    total += index;\n}}\nprint(total);\n',sum(range(1,n+1)),'intermediate')
        add('skip_loop',f'Use a while loop to sum the integers 1 through {n}, skipping 2.',f'var index = 0;\nvar total = 0;\nwhile index < {n} {{\n    index += 1;\n    if index == 2 {{ continue; }}\n    total += index;\n}}\nprint(total);\n',sum(range(1,n+1))-2,'intermediate')
        add('typed_function',f'Define a pure decimal function that adds {n} to its input, then print its result for 0.5.',f'pure funcra offset(value: decimal) -> decimal {{\n    return value + {n}.0d;\n}}\nprint(offset(0.5d));\n',f'{n}.5','intermediate')
    for a,b in [(1,4),(2,5),(3,6),(4,7),(5,8),(6,9),(7,1),(8,1)]:
        add('decimal_sum',f'Print the exact decimal sum of 0.{a} and 0.{b}.',f'print(0.{a}d + 0.{b}d);\n',f'{(a+b)//10}.{(a+b)%10}','intermediate')
        add('array_decimal',f'Create a two-element decimal array containing 0.{a} and 0.{b}; print its first element.',f'bind values: array<decimal, 2> = [array: 0.{a}d, 0.{b}d];\nprint(values[0]);\n',f'0.{a}','intermediate')
    for name in ('compiler','dataset','tensor','language','diagnostic','validation','runtime','function'):
        add('string_literal',f'Print the word {name}.',f'print("{name}");\n',name)
        add('string_equality',f'Compare the string {name} with itself and print the Boolean result.',f'print("{name}" == "{name}");\n','true')
    return sorted(check_all(out + algorithms()),key=lambda r:r['id'])
