from setuptools import setup, Extension
import pybind11

ext_modules = [
    Extension(
        'cpp_search',
        ['cpp_search/thc.cpp', 'cpp_search/evaluate.cpp', 'cpp_search/search.cpp', 'cpp_search/bindings.cpp'],
        include_dirs=[pybind11.get_include(), 'cpp_search'],
        language='c++',
        extra_compile_args=['-std=c++11', '-O3']
    ),
]

# Project metadata lives in pyproject.toml; this file only defines the C++ extension.
setup(
    ext_modules=ext_modules,
)
