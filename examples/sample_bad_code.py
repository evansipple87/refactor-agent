"""
sample_bad_code.py - Intentionally messy Python for testing refactor-agent.

This file contains numerous code quality issues:
- Poor naming (single letters, misleading names)
- Functions that are too long and complex
- Unused imports
- Missing type hints and docstrings
- Repeated logic (DRY violations)
- Magic numbers
- Deep nesting
- Dead code
"""
import os
import sys
import json
import math
import re
import datetime
import collections  # unused
import threading    # unused

# magic numbers scattered everywhere
X = 3.14159
Y = 2.71828
Z = 1337

def f(x, y, z):
    r = 0
    if x > 0:
        if y > 0:
            if z > 0:
                r = x * y * z
            else:
                r = x * y
        else:
            if z > 0:
                r = x * z
            else:
                r = x
    else:
        if y > 0:
            r = y
        else:
            r = 0
    return r


def doStuff(lst, flag, n):
    """Does stuff."""
    result = []
    temp = []
    total = 0
    for i in range(len(lst)):
        v = lst[i]
        if flag == True:
            if v % 2 == 0:
                temp.append(v)
                total = total + v
        else:
            if v % 2 != 0:
                temp.append(v)
                total = total + v
    
    for i in range(len(temp)):
        if i < n:
            result.append(temp[i])
    
    avg = 0
    if len(temp) > 0:
        avg = total / len(temp)
    
    # old code, keeping just in case
    # for x in lst:
    #     result.append(x * 2)
    
    return result, avg


def processUser(d):
    n = d.get('name')
    a = d.get('age')
    e = d.get('email')
    
    if n == None:
        n = 'Unknown'
    if a == None:
        a = 0
    if e == None:
        e = ''
    
    valid = True
    errors = []
    
    if len(n) < 2:
        valid = False
        errors.append('name too short')
    if len(n) > 100:
        valid = False
        errors.append('name too long')
    if a < 0:
        valid = False
        errors.append('age negative')
    if a > 150:
        valid = False
        errors.append('age too large')
    if e != '' and '@' not in e:
        valid = False
        errors.append('email invalid')
    
    if valid:
        # duplicate logic from another function
        result = {}
        result['name'] = n.strip().title()
        result['age'] = a
        result['email'] = e.lower()
        result['created_at'] = str(datetime.datetime.now())
        result['status'] = 'active'
        return result, None
    else:
        return None, errors


def validateData(d):
    n = d.get('name')
    a = d.get('age')
    e = d.get('email')
    
    if n == None:
        n = 'Unknown'
    if a == None:
        a = 0
    if e == None:
        e = ''
    
    valid = True
    errors = []
    
    if len(n) < 2:
        valid = False
        errors.append('name too short')
    if len(n) > 100:
        valid = False
        errors.append('name too long')
    if a < 0:
        valid = False
        errors.append('age negative')
    if a > 150:
        valid = False
        errors.append('age too large')
    if e != '' and '@' not in e:
        valid = False
        errors.append('email invalid')
        
    return valid, errors


class dataManager:
    def __init__(self):
        self.d = {}
        self.l = []
        self.c = 0
    
    def add(self, k, v):
        if k in self.d:
            print("key already exists")
            return False
        self.d[k] = v
        self.l.append(k)
        self.c = self.c + 1
        return True
    
    def get(self, k):
        if k in self.d:
            return self.d[k]
        else:
            return None
    
    def remove(self, k):
        if k not in self.d:
            print("key not found")
            return False
        del self.d[k]
        self.l.remove(k)
        self.c = self.c - 1
        return True
    
    def getAll(self):
        res = []
        for k in self.l:
            res.append({'key': k, 'value': self.d[k]})
        return res
    
    def count(self):
        return self.c
    
    def search(self, q):
        results = []
        for k in self.l:
            v = self.d[k]
            if type(v) == str:
                if q.lower() in v.lower():
                    results.append({'key': k, 'value': v})
            elif type(v) == dict:
                for field in v:
                    if type(v[field]) == str:
                        if q.lower() in v[field].lower():
                            results.append({'key': k, 'value': v})
                            break
        return results


def calculate(op, a, b):
    if op == 'add':
        return a + b
    elif op == 'sub':
        return a - b
    elif op == 'mul':
        return a * b
    elif op == 'div':
        if b == 0:
            return None
        return a / b
    elif op == 'pow':
        return a ** b
    elif op == 'mod':
        if b == 0:
            return None
        return a % b
    else:
        return None


def readFile(path):
    try:
        f = open(path, 'r')
        data = f.read()
        f.close()
        return data
    except:
        return None


def writeFile(path, data):
    try:
        f = open(path, 'w')
        f.write(data)
        f.close()
        return True
    except:
        return False


# This function is never called anywhere
def _dead_function_that_does_nothing(x, y):
    result = x + y
    result2 = x - y
    result3 = x * y
    return result


if __name__ == '__main__':
    dm = dataManager()
    dm.add('user1', {'name': 'alice', 'age': 30, 'email': 'alice@example.com'})
    dm.add('user2', {'name': 'bob', 'age': 25, 'email': 'bob@example.com'})
    
    r, e = processUser({'name': 'charlie', 'age': 35, 'email': 'charlie@test.com'})
    if r:
        print(r)
    
    res, avg = doStuff([1,2,3,4,5,6,7,8,9,10], True, 3)
    print(res, avg)
