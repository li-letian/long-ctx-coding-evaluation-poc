# avaloniaui__avalonia-16090


# avaloniaui__avalonia-16090


Mac App Store SandBox File Access with Bookmarks feature
**Is your feature request related to a problem? Please describe.**
OSX native lib can have support for managing file access bookmarks in sandbox.

**What is sandbox bookmarks?**

By default your app in sandbox have no access to any file in the system. You can request access to Downloads/Desktop/Home folders in your entitlements - but this is a bad practice. Best practice - is to get access to the files only over system OpenFileDialog and SaveFileDialog. This is tricky:

1. you should get`NSURL` from dialog and put it into bookmarks
2. result of creation a bookmark - is byte array with bookmark identifier. You should save it anywhere so you can create a `NSURL` object from it later, after app restart for instance.
3. Before and after access to the file you should call startAccess and StopAccess methods of `NSURL`.

[Sandbox Bookmarks Apple Documentation](https://developer.apple.com/library/archive/documentation/Security/Conceptual/AppSandboxDesignGuide/AppSandboxInDepth/AppSandboxInDepth.html#//apple_ref/doc/uid/TP40011183-CH3-SW16)

**Describe the solution you'd like**
1. analyze code in https://github.com/leighmcculloch/AppSandboxFileAccess . It's an objectiveC library with all logic we need realized.
2. enrich `IAvnSystemDialogs` to support sandbox, create an interface to work with NSURL objects (get bookmark data, create url from bookmark data, delete bookmark, open bookmark, close bookmark, etc.).
3. create it in osx native lib and register it correctly to fulfill COM requirements (is there any guide for this?)
4. realize interface and test it in real sandboxed app


**Direct API changes(my thoughts):**
1. Add MacOSSandbox flag into `MacOSPlatformOptions`.
2. Check this flag in `IAvnSystemDialogs` realization and if it's true - add all selected `NSURL` to bookmarks and return bookmark data `byte[][]` for every `NSURL`.
3. Add `IAvnSandBoxBookmarks` interface with:
    * bool DeleteBookmark(byte[])
    * IDisposable OpenBookmark(byte[]) - dispose will close bookmark
